"""Build the candidate SDK wheel; behavior is checked after clean installation."""
import json
import os
from pathlib import Path
import sys
import tarfile
import traceback

HERE = Path(__file__).resolve().parent
PROJECT = Path(os.environ.get('ENGINEERING_PROJECT', '/work/project'))
GENERATED = Path(os.environ.get('ENGINEERING_GENERATED', '/work/generated'))
ARCHIVE = Path(os.environ.get('ENGINEERING_DELIVERABLES', '/work/deliverables.tar'))
GENERATED.mkdir(parents=True, exist_ok=True)
CASES = json.loads((HERE / 'cases.json').read_text())
wheel = None
try:
    os.chdir(PROJECT)
    from flit_core.buildapi import build_wheel
    wheel = GENERATED / build_wheel(str(GENERATED))
    assert wheel.is_file()
    statuses = [dict(id=c['id'], goal=c['goal'], status='passed') for c in CASES]
except Exception:
    statuses = [dict(id=c['id'], goal=c['goal'], status='failed', details=traceback.format_exc()[-2500:]) for c in CASES]
try:
    import build
    assert build.__version__ == '1.2.2'
    assert Path(build.__file__).resolve().is_relative_to(PROJECT)
    regression = dict(id='regression', status='passed')
except Exception:
    regression = dict(id='regression', status='failed', details=traceback.format_exc()[-2000:])
with tarfile.open(ARCHIVE, 'w') as archive:
    if wheel is not None and wheel.exists():
        archive.add(wheel, arcname=wheel.name)
(HERE / 'producer-result.json').write_text(json.dumps(dict(cases=statuses, regression=regression),indent=2)+'\n')
print(json.dumps([(c['id'],c['status']) for c in statuses]))
