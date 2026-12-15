"""Full regression in disposable databases; optional before-change calendar oracle."""
from pathlib import Path
import os,sys,tempfile,subprocess
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/jan1-week-20261214'
runtime=Path(tempfile.mkdtemp(prefix='luotu-jan1-tests-'))
env={**os.environ,'DATABASE_URL':f'sqlite:///{runtime}/main.db','ANALYTICS_DATABASE_URL':f'sqlite:///{runtime}/analytics.db','UPLOAD_DIR':str(runtime/'uploads'),'EXPORT_DIR':str(runtime/'exports'),'TRANSLATION_ENABLED':'false','LLM_ENABLED':'false','CLEAN_BACKGROUND_ENABLED':'false'}
base='--baseline' in sys.argv
label='baseline-full' if base else 'backend-full'
code="import pytest;raise SystemExit(pytest.main(['tests/','-q','--junitxml='+"+repr(str(OUT/(label+'.xml')))+"]))"
if base:
    code="from pathlib import Path;import app.services.data_period as p;s=Path(p.__file__).read_text();s=s.replace('year = start.year + (start.toordinal() + 6 > date(start.year, 12, 31).toordinal())\\n        first = date(year, 1, 1)\\n        week = (start.toordinal() - (first.toordinal() - first.weekday())) // 7 + 1','year, week, _ = start.isocalendar()');start=s.index('    if not 1 <= week <= year_week_count(year):');end=s.index('    return year * 100 + week',start);s=s[:start]+'    date.fromisocalendar(year, week, 1)\\n'+s[end:];exec(compile(s,p.__file__,'exec'),p.__dict__);"+code
with (OUT/(label+'.log')).open('w') as f:r=subprocess.run([str(ROOT/'backend/.venv/bin/python'),'-c',code],env=env,cwd=ROOT/'backend',stdout=f,stderr=subprocess.STDOUT)
print(label,r.returncode);sys.exit(r.returncode)
