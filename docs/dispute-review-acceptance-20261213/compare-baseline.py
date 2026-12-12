"""Reproduce related failures on current backend with this task's only backend logic removed."""
import os,re,json,shutil,tempfile,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/dispute-review-20261213';label='backend-all' if '--full' in sys.argv else 'backend-related';input_log='backend-all-isolated.log' if '--full' in sys.argv else 'backend-related.log';base=Path(tempfile.mkdtemp(prefix='luotu-dispute-baseline-'))
shutil.copytree(ROOT/'backend',base/'backend',ignore=shutil.ignore_patterns('.venv','.env','outputs','uploads','exports','__pycache__','*.pyc','.pytest_cache'))
for name in ['frontend','sample_data','scripts','docs']:(base/name).symlink_to(ROOT/name,target_is_directory=True)
p=base/'backend/app/api/match_api.py';s=p.read_text();block='''    if payload.get("disputed"):
        dispute_reason = payload.get("reason")
        if not isinstance(dispute_reason, str) or not dispute_reason.strip():
            raise HTTPException(status_code=400, detail="暂存争议需填写原因")
        if len(dispute_reason.strip()) > 500:
            raise HTTPException(status_code=400, detail="争议原因不能超过500字")
''';assert s.count(block)==1;s=s.replace(block,'');p.write_text(s)
failed=list(dict.fromkeys(re.findall(r'^(?:FAILED|ERROR) (\S+)',(OUT/input_log).read_text(),re.M)));assert failed
args=[str(ROOT/'backend/.venv/bin/python'),'-m','pytest',*[str(base/path.split('::')[0])+'::'+path.split('::',1)[1] for path in failed],'-q','--tb=short']
env={**os.environ,'PYTHONPATH':str(base/'backend'),'DATABASE_URL':f'sqlite:///{base}/main.db','ANALYTICS_DATABASE_URL':f'sqlite:///{base}/analytics.db'}
with (OUT/(label+'-baseline.log')).open('w') as log:r=subprocess.run(args,cwd=base/'backend',env=env,stdout=log,stderr=subprocess.STDOUT)
reproduced=re.findall(r'^(?:FAILED|ERROR) (\S+)',(OUT/(label+'-baseline.log')).read_text(),re.M)
def normalize(nodeid):
    return nodeid.split('backend/', 1)[-1]
same_failures={normalize(nodeid) for nodeid in failed}=={normalize(nodeid) for nodeid in reproduced}
(OUT/(label+'-baseline.json')).write_text(json.dumps({'baseline':str(base),'changeRemoved':'Only dispute reason type/blank/length validation; no other working-tree change removed. No business source edited.','originalFailures':failed,'baselineFailures':reproduced,'sameFailures':same_failures,'returncode':r.returncode},ensure_ascii=False,indent=2))
assert same_failures,(failed,reproduced)
print('Baseline rerun without dispute validation:',len(reproduced))
