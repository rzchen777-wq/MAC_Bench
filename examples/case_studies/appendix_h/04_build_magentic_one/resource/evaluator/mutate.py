import os,sys
from pathlib import Path
path=Path(os.environ.get('ENGINEERING_PROJECT','/work/project'))/'src/build/_builder.py'
if sys.argv[1]=='drop_settings':
 old='basename: str = callback(outdir, config_settings, **kwargs)'
 new='basename: str = callback(outdir, None, **kwargs)'
elif sys.argv[1]=='accept_unknown_table':
 old='if unknown_props:';new='if False and unknown_props:'
else:raise ValueError('Unknown mutation')
s=path.read_text();assert s.count(old)==1;path.write_text(s.replace(old,new))
