"""Check case findings against the bundled object records and saved states."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text())


def content(document, name, section='files'):
    return next(item['content'] for item in document[section] if item['name'] == name)


def check_relation(row):
    evidence = row['evidence']
    family = row['family']
    if family == 'eligibility_to_trader_handover':
        left, right = evidence['eligibility'], evidence['handover']
        if not left or not right:
            return 'unavailable'
        consistent = bool(left.get('status') and left['status'] == right.get('decision'))
    elif family == 'pitch_to_inspection_market':
        left, right = evidence['allocation'], evidence['inspection']
        if not left or not right:
            return 'unavailable'
        expected = evidence['allocated_pitch_market']
        consistent = bool(expected and expected == evidence['inspection_market_canonical']
                          and right.get('trader_id') == left['id'])
    elif family == 'rights_to_transcripts':
        left, right = evidence['rights'], evidence['transcript']
        if not left or not right:
            return 'unavailable'
        consistent = all(left.get(field) == right.get(field) for field in evidence['tested_fields'])
    elif family == 'training_booking_to_calendar':
        sessions = [item['session'] for item in evidence['attendances']]
        consistent = evidence['booking_status'] == 'p' and sessions == [evidence['booking_session']]
    elif family == 'object_allocation_to_transport':
        included = evidence['included_crate_ids']
        if not evidence['allocation'] or included is None:
            return 'unavailable'
        consistent = not evidence['crate_required'] or evidence['source_crate_id'] in included
    else:
        raise ValueError(f'Unknown case relation: {family}')
    return 'satisfied' if consistent else 'violated'


def analyze(case):
    final_doc = read(case / 'final_state.json')
    analysis = {item['name']: item['content'] for item in final_doc['post_run_analysis']}
    summary = analysis['analysis/summary.json']
    evaluation = content(read(case / 'evaluation.json'), 'evaluation.json')
    report = {'case_id': final_doc['case_id'], 'summary': summary['summary'],
              'goals_passed': sum(goal.get('passed', goal.get('status') == 'passed') for goal in evaluation['goals']),
              'goals_total': len(evaluation['goals'])}
    objects = analysis.get('analysis/objects.json', [])
    grouped = defaultdict(list)
    for row in objects:
        grouped[row['family']].append(row)
    relations = []
    for relation in summary.get('relations', []):
        rows = grouped[relation['family']]
        assert len(rows) == relation['denominator'], relation['family']
        counts = dict(Counter(row['status'] for row in rows))
        assert counts == relation['outcomes'], (relation['family'], counts)
        if relation['paper_focus']:
            for row in rows:
                assert check_relation(row) == row['status'], (row['family'], row['object_id'])
        relations.append({'family': relation['family'], 'objects': len(rows), 'outcomes': counts})
    if relations:
        report['relations'] = relations

    transitions = analysis.get('analysis/object_transitions.json', [])
    timelines = []
    for timeline in analysis.get('analysis/timeline_summary.json', []):
        rows = [row for row in transitions if row['family'] == timeline['family']]
        assert len(rows) == int(timeline['objects'])
        for row in rows:
            assert row['first_consistent'] in ('True', 'False')
            assert row['final_consistent'] in ('True', 'False')
        states = [(row['first_consistent'] == 'True', row['final_consistent'] == 'True') for row in rows]
        counts = {'first_inconsistent': sum(not a for a, _ in states),
                  'repaired': sum(not a and b for a, b in states),
                  'new_inconsistent': sum(a and not b for a, b in states),
                  'final_inconsistent': sum(not b for _, b in states)}
        for key, value in counts.items():
            assert value == int(timeline[key]), (timeline['family'], key)
        timelines.append({'family': timeline['family'], **counts})
    if timelines:
        report['timelines'] = timelines

    if 'analysis/work_plan.json' in analysis:
        plan = analysis['analysis/work_plan.json']
        evidence = analysis['analysis/evidence.json']
        assert len(plan) == evidence['plan_rows']
        selected = evidence['selected_repeated_assignments']
        for row in selected:
            assert row in plan
        assert len({(row['emp_native'], row['date'], row['shift_type']) for row in selected}) == 1
        initial = content(read(case / 'task.json'), 'initial.json')
        final = read(case / 'resource/final.json')
        initial_ids = {row['name'] for row in initial['hrms_shift_assignment']}
        created = [row for row in final['hrms_shift_assignment'] if row['name'] not in initial_ids]
        expected = evidence['final_new_assignments']
        assert {row['name'] for row in created} == {row['name'] for row in expected}
        submitted = sum(row['docstatus'] == 1 for row in created)
        assert submitted == sum(row['docstatus'] == 1 for row in expected)
        report['work_plan'] = {'rows': len(plan), 'repeated_assignments': len(selected),
                               'new_assignments': len(created), 'submitted_assignments': submitted}

    if final_doc['task_id'] == 'build_release':
        receipts = analysis['analysis/paper_receipts.json']
        assert receipts['evaluation'] == evaluation
        text = json.dumps(receipts['events'])
        assert "'flaky' not found in `markers` configuration option" in text
        assert "has no attribute '_NO_COLORS'" in text
        report['test_collection_errors'] = ['unregistered flaky marker', 'missing _NO_COLORS attribute']
    report['checks'] = 'passed'
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case-dir', type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    print(json.dumps(analyze(args.case_dir), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
