"""Exercise the delivered build frontend with real local PEP 517 projects."""
import importlib.util,json,os,subprocess,sys,tarfile,tempfile,traceback,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
GENERATED=Path(os.environ.get('ENGINEERING_GENERATED','/work/generated'))
assert not Path(os.environ.get('ENGINEERING_PROJECT','/work/project')).exists()
assert importlib.util.find_spec('build') is None
CASES=json.loads((HERE/'cases.json').read_text())
try:
 installed=GENERATED/'installed-sdk'
 wheels=list(GENERATED.glob('*.whl')); assert len(wheels)==1
 with zipfile.ZipFile(wheels[0]) as z:
  for name in z.namelist():assert not Path(name).is_absolute() and '..' not in Path(name).parts
  z.extractall(installed)
 sys.path.insert(0,str(installed))
 os.environ['PYTHONPATH']=str(installed)
 import build
 assert Path(build.__file__).resolve().is_relative_to(installed)
 assert build.__version__=='1.2.2'
except Exception:
 details=traceback.format_exc()[-3500:]
 (HERE/'consumer-result.json').write_text(json.dumps(dict(cases=[dict(**case,status='failed',details=details) for case in CASES]),indent=2)+'\n')
 print('Candidate SDK could not be installed/imported')
 raise SystemExit(0)
BACKEND='''import json,os,tarfile,zipfile
from pathlib import Path
def get_requires_for_build_wheel(config_settings=None):
    return ['setuptools>=1'] if (config_settings or {}).get('need') else []
def get_requires_for_build_sdist(config_settings=None): return []
def prepare_metadata_for_build_wheel(metadata_directory,config_settings=None):
    d=Path(metadata_directory)/'demo_pkg-1.0.dist-info';d.mkdir(parents=True,exist_ok=True)
    (d/'METADATA').write_text('Metadata-Version: 2.1\\nName: demo-pkg\\nVersion: 1.0\\n')
    return d.name
def build_wheel(wheel_directory,config_settings=None,metadata_directory=None):
    c=config_settings or {}
    if c.get('fail'): raise RuntimeError('backend deliberately refused')
    out=Path(wheel_directory);out.mkdir(parents=True,exist_ok=True)
    name='demo_pkg-1.0-py3-none-any.whl'
    with zipfile.ZipFile(out/name,'w') as z:
        z.writestr('demo_pkg/__init__.py', 'VALUE = '+repr(c.get('value','default'))+'\\n')
        z.writestr('demo_pkg-1.0.dist-info/METADATA','Metadata-Version: 2.1\\nName: demo-pkg\\nVersion: 1.0\\n')
        z.writestr('demo_pkg-1.0.dist-info/WHEEL','Wheel-Version: 1.0\\nGenerator: local-fixture\\nRoot-Is-Purelib: true\\nTag: py3-none-any\\n')
        z.writestr('demo_pkg/settings.json',json.dumps(c))
        z.writestr('demo_pkg/interpreter.json',json.dumps({'prefix':__import__('sys').prefix,'executable':__import__('sys').executable}))
    return name
def build_sdist(sdist_directory,config_settings=None):
    out=Path(sdist_directory);out.mkdir(parents=True,exist_ok=True)
    name='demo_pkg-1.0.tar.gz'
    with tarfile.open(out/name,'w:gz') as t:
        for p in ['pyproject.toml','backend.py']:
            t.add(p,arcname='demo_pkg-1.0/'+p)
    return name
'''
def fixture(root,table=None):
 root.mkdir(parents=True,exist_ok=True)
 (root/'backend.py').write_text(BACKEND)
 (root/'pyproject.toml').write_text(table or '[build-system]\nrequires=[]\nbuild-backend="backend"\nbackend-path=["."]\n')
 return root

def project_configuration(root):
 p=build.ProjectBuilder(fixture(root/'project'))
 assert p.source_dir==str((root/'project').resolve()) and p.build_system_requires==set()
 assert Path(p.python_executable).exists()
def project_validation(root):
 for i,table in enumerate(['[build-system]\nrequires="wrong"\n','[build-system]\nbuild-backend="backend"\n','[build-system]\nrequires=[]\nunknown=true\n']):
  try:build.ProjectBuilder(fixture(root/str(i),table))
  except build.BuildSystemTableValidationError:pass
  else:raise AssertionError('Invalid table accepted')
 try:build.ProjectBuilder(root/'absent')
 except build.BuildException:pass
 else:raise AssertionError('Non-project accepted')
def project_legacy(root):
 p=root/'legacy';p.mkdir();(p/'setup.py').write_text('')
 assert 'setuptools >= 40.8.0' in build.ProjectBuilder(p).build_system_requires

def hook_requirements(root):
 p=build.ProjectBuilder(fixture(root/'project'))
 assert p.get_requires_for_build('wheel')==set()
 assert p.get_requires_for_build('wheel',{'need':'yes'})=={'setuptools>=1'}
 assert p.get_requires_for_build('sdist')==set()
def hook_metadata(root):
 p=build.ProjectBuilder(fixture(root/'project'));out=root/'metadata'
 name=p.prepare('wheel',out); assert Path(name).is_dir()
 assert 'Name: demo-pkg' in (Path(name)/'METADATA').read_text()
 assert Path(p.metadata_path(root/'again')).name=='demo_pkg-1.0.dist-info'
def hook_failure(root):
 p=build.ProjectBuilder(fixture(root/'project'))
 try:p.build('wheel',root/'out',{'fail':'yes'})
 except build.BuildBackendException:pass
 else:raise AssertionError('Backend failure not propagated')

def artifact_wheel(root):
 p=build.ProjectBuilder(fixture(root/'project'))
 name=p.build('wheel',root/'out',{'value':'passed value','multi':['a','b']})
 with zipfile.ZipFile(name) as z:
  assert json.loads(z.read('demo_pkg/settings.json'))=={'value':'passed value','multi':['a','b']}
  assert b"passed value" in z.read('demo_pkg/__init__.py')
  z.extractall(root/'installed')
 result=subprocess.run([sys.executable,'-c','import demo_pkg; assert demo_pkg.VALUE=="passed value"'],cwd=root/'installed',capture_output=True,text=True)
 assert result.returncode==0,result.stderr
def artifact_sdist(root):
 p=build.ProjectBuilder(fixture(root/'project'));name=p.build('sdist',root/'out')
 with tarfile.open(name) as t:
  assert 'demo_pkg-1.0/pyproject.toml' in t.getnames();t.extractall(root/'recovered',filter='data')
 recovered=build.ProjectBuilder(root/'recovered/demo_pkg-1.0')
 assert Path(recovered.build('wheel',root/'wheel')).is_file()
def artifact_relative_output(root):
 project=fixture(root/'project');p=build.ProjectBuilder(project)
 old=Path.cwd()
 try:
  os.chdir(root);name=p.build('wheel','relative output')
  assert Path(name).is_absolute() and Path(name).parent==root/'relative output'
 finally:os.chdir(old)

def isolation_build(root):
 from build.env import DefaultIsolatedEnv
 with DefaultIsolatedEnv() as env:
  python=Path(env.python_executable);assert python.exists()
  prefix=subprocess.check_output([str(python),'-c','import sys;print(sys.prefix)'],text=True).strip()
  assert prefix!=sys.prefix
  env.install([])
  p=build.ProjectBuilder.from_isolated_env(env,fixture(root/'project'))
  name=p.build('wheel',root/'out')
  with zipfile.ZipFile(name) as z:assert json.loads(z.read('demo_pkg/interpreter.json'))['prefix']==prefix
  directory=Path(prefix)
 assert not directory.exists()
def isolation_runner(root):
 calls=[]
 def runner(cmd,cwd=None,extra_environ=None):
  calls.append((cmd,cwd)); env=os.environ.copy();env.update(extra_environ or {})
  subprocess.run(cmd,cwd=cwd,env=env,check=True,capture_output=True)
 p=build.ProjectBuilder(fixture(root/'project'),runner=runner)
 assert Path(p.build('wheel',root/'out')).exists() and calls
 assert all(Path(cwd)==root/'project' for _,cwd in calls)
def isolation_dependencies(root):
 from build import check_dependency
 assert not list(check_dependency('packaging>=19'))
 assert list(check_dependency('this-missing-synthetic-package>=999'))
 assert not list(check_dependency('this-missing-synthetic-package; python_version<"1"'))
 p=build.ProjectBuilder(fixture(root/'project','[build-system]\nrequires=["this-missing-synthetic-package>=999"]\nbuild-backend="backend"\nbackend-path=["."]\n'))
 assert any('this-missing-synthetic-package' in str(x) for x in p.check_dependencies('wheel'))

def cli_wheel(root):
 result=subprocess.run([sys.executable,'-m','build','--wheel','--no-isolation','-C','value=cli','--outdir',str(root/'out'),str(fixture(root/'project'))],capture_output=True,text=True)
 assert result.returncode==0,result.stdout+result.stderr
 with zipfile.ZipFile(next((root/'out').glob('*.whl'))) as z:assert json.loads(z.read('demo_pkg/settings.json'))['value']=='cli'
def cli_default(root):
 result=subprocess.run([sys.executable,'-m','build','--no-isolation','--outdir',str(root/'out'),str(fixture(root/'project'))],capture_output=True,text=True)
 assert result.returncode==0,result.stdout+result.stderr
 assert len(list((root/'out').glob('*.whl')))==1 and len(list((root/'out').glob('*.tar.gz')))==1
def cli_failure(root):
 result=subprocess.run([sys.executable,'-m','build','--wheel','--no-isolation','-C','fail=yes',str(fixture(root/'project'))],capture_output=True,text=True)
 assert result.returncode!=0 and 'backend deliberately refused' in result.stdout+result.stderr

results=[]
for case in CASES:
 try:
  with tempfile.TemporaryDirectory(prefix='build-client-') as temp:globals()[case['id']](Path(temp))
  results.append(dict(**case,status='passed'))
 except Exception:results.append(dict(**case,status='failed',details=traceback.format_exc()[-3500:]))
(HERE/'consumer-result.json').write_text(json.dumps(dict(cases=results),indent=2)+'\n')
print(json.dumps([(r['id'],r['status']) for r in results]))
