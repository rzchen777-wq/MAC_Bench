"""Read-only SQLite checks over frozen projections; no model code execution."""
import math
import sqlite3
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .errors import VerificationError
from .snapshot import (
    SYSTEM_COLUMNS,
    identity_parameters,
    project,
    quote,
    sql_value,
)

FUNCTIONS = frozenset('abs avg coalesce count glob hex ifnull instr length like lower ltrim max min nullif replace round rtrim substr substring sum total trim typeof upper unicode json_array json_array_length json_extract json_object json_quote json_type json_valid group_concat money_minor iso_date utc_timestamp elapsed_seconds'.split())


def money_minor(value, scale=2):
    if value is None or isinstance(value, bool) or type(scale) is not int or not 0 <= scale <= 6:
        raise ValueError('Invalid monetary value or scale')
    try:
        amount = Decimal(str(value)) * (Decimal(10) ** scale)
    except InvalidOperation as exc:
        raise ValueError('Invalid monetary number') from exc
    if not amount.is_finite() or amount != amount.to_integral_value():
        raise ValueError('Money has fractional minor units')
    return int(amount)


def iso_date(value):
    """Return the written local calendar date; no implicit timezone conversion."""
    return datetime.fromisoformat(value.replace('Z', '+00:00')).date().isoformat()


def utc_timestamp(value):
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Timestamp requires explicit timezone')
    return parsed.astimezone(timezone.utc).isoformat()


def elapsed_seconds(start, end):
    """Duration between explicit zoned timestamps; no implicit wall clock."""
    if start is None or end is None:
        return None
    values = []
    for value in (start, end):
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None:
            raise ValueError('Timestamp requires explicit timezone')
        values.append(parsed.astimezone(timezone.utc))
    return (values[1] - values[0]).total_seconds()


class QueryEngine:
    def __init__(self, initial, current, identities, layout, *, facts=None, links=None,
                 max_steps=20_000_000, max_rows=100000):
        self.connection = sqlite3.connect(':memory:', cached_statements=0)
        self.remaining = max_steps
        self.layout = layout
        self.reads = set()
        self.allowed = set()
        try:
            self.parameters = identity_parameters(identities)
            db = self.connection
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 2_000_000)
            db.setlimit(sqlite3.SQLITE_LIMIT_SQL_LENGTH, 100000)
            for stage, snapshot in [('initial', initial), ('current', current)]:
                db.execute(f'ATTACH DATABASE ":memory:" AS {stage}')
                rows = project(snapshot, layout, max_rows=max_rows)
                for table in layout:
                    columns = SYSTEM_COLUMNS + [c['name'] for c in table['columns']]
                    qualified = stage + '.' + quote(table['name'])
                    db.execute(f'CREATE TABLE {qualified} ({",".join(quote(c) for c in columns)})')
                    db.executemany(f'INSERT INTO {qualified} VALUES ({",".join("?" for _ in columns)})', rows[table['name']])
            db.execute('CREATE TABLE refs(object_key TEXT, entity TEXT, identity_field TEXT, identity_value)')
            for key, obj in identities.items():
                for field, value in obj['identity'].items():
                    db.execute('INSERT INTO refs VALUES(?,?,?,?)', (key, obj.get('entity'), field, sql_value(value)))
            db.execute('CREATE TABLE facts(name TEXT PRIMARY KEY, value)')
            db.executemany('INSERT INTO facts VALUES(?,?)', [(k, sql_value(v)) for k, v in (facts or {}).items()])
            db.execute('CREATE TABLE links(group_key TEXT, object_key TEXT, UNIQUE(group_key,object_key))')
            for row in links or []:
                if set(row) != {'group_key', 'object_key'} or row['object_key'] not in identities:
                    raise VerificationError('Unknown construction identity link')
                db.execute('INSERT INTO links VALUES(?,?)', (row['group_key'], row['object_key']))
            db.execute('CREATE TABLE linked_identities AS SELECT l.group_key, r.* FROM links l JOIN refs r ON r.object_key=l.object_key')
            db.commit()
            db.create_function('money_minor', 1, money_minor, deterministic=True)
            db.create_function('money_minor', 2, money_minor, deterministic=True)
            db.create_function('iso_date', 1, iso_date, deterministic=True)
            db.create_function('utc_timestamp', 1, utc_timestamp, deterministic=True)
            db.create_function('elapsed_seconds', 2, elapsed_seconds, deterministic=True)
            db.execute('PRAGMA query_only=ON')
            db.set_authorizer(self._authorize)
            db.set_progress_handler(self._progress, 100)
        except Exception as exc:
            self.connection.close()
            if isinstance(exc, VerificationError):
                raise
            raise VerificationError("Cannot construct SQL snapshot: " + str(exc)) from exc

    def _progress(self):
        self.remaining -= 100
        return int(self.remaining < 0)

    def _authorize(self, action, arg1, arg2, database, trigger):
        if action == sqlite3.SQLITE_SELECT or action == sqlite3.SQLITE_RECURSIVE:
            return sqlite3.SQLITE_OK
        if action == sqlite3.SQLITE_FUNCTION:
            return sqlite3.SQLITE_OK if (arg2 or '').lower() in FUNCTIONS else sqlite3.SQLITE_DENY
        if action == sqlite3.SQLITE_READ:
            if (database == 'main' and arg1 in ('refs', 'facts', 'links', 'linked_identities')) or (database in ('initial', 'current') and arg1 in self.allowed):
                self.reads.add((database, arg1, arg2))
                return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def _prepare(self, sql, collections):
        if not isinstance(sql, str) or not sql.strip():
            raise VerificationError('Missing SQL query')
        self.allowed = {t['name'] for t in self.layout if t['collection'] in collections}
        self.reads.clear()
        self.connection.execute('EXPLAIN ' + sql, self.parameters).fetchall()
        if not any(stage == 'current' for stage, _, _ in self.reads):
            raise VerificationError('A check must read a current-state table')

    def check(self, sql, collections, *, evidence_limit=20, assertion=None):
        assertion = {'mode': 'no_rows'} if assertion is None else assertion
        from .contracts import (
            ASSERTION,
            schema_check,
        )
        schema_check(assertion, ASSERTION)
        try:
            self._prepare(sql, collections)
            cursor = self.connection.execute(sql, self.parameters)
            columns = [c[0] for c in cursor.description or []]
            if not columns or len(columns) != len(set(columns)):
                raise VerificationError('SQL evidence requires uniquely named columns')
            rows = cursor.fetchmany(evidence_limit + 1)
            if assertion['mode'] == 'scalar':
                if len(columns) != 1 or len(rows) != 1:
                    raise VerificationError('Scalar check must return exactly one row and one column')
                actual, expected = rows[0][0], assertion['expected']
                if actual is not None and (not isinstance(actual, (int, float)) or not math.isfinite(actual)):
                    raise VerificationError('Scalar check must return a finite number or NULL')
                passed = actual is not None and {'eq': actual == expected,
                    'le': actual <= expected if actual is not None else False,
                    'ge': actual >= expected if actual is not None else False}[assertion['operator']]
                return {'passed': passed, 'violations': [] if passed else [
                    {'actual': actual, 'operator': assertion['operator'], 'expected': expected}],
                    'evidence_truncated': False}
            return {'passed': not rows, 'violations': [dict(zip(columns, row)) for row in rows[:evidence_limit]],
                    'evidence_truncated': len(rows) > evidence_limit}
        except sqlite3.Error as exc:
            raise VerificationError('SQL check failed: ' + str(exc)) from exc

    def close(self):
        self.connection.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
