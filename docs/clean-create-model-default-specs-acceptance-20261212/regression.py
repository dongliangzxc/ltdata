"""Run frontend and affected backend suites, plus a backend-identical baseline copy.

The feature only changes frontend files. Backend app/tests are copied byte for byte
without .env or runtime data to prove whether backend failures depend on this change.
"""
import hashlib, json, os, shutil, subprocess, tempfile, xml.etree.ElementTree as ET
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-create-model-default-specs-20261212'))
OUT.mkdir(parents=True,exist_ok=True)
PYTHON=ROOT/'backend/.venv/bin/python';NODE=os.environ.get('QA_NODE','node')
FILES=['test_models_api_category.py','test_models_api_permissions.py','test_models_status_operator.py','test_model_review.py','test_clean_api.py','test_match_series_filter.py','test_metadata_api.py','test_match_api.py','test_brands_api.py','test_brands_api_permissions.py','test_metadata_spec_syncer.py']
BASE=Path(tempfile.mkdtemp(prefix='luotu-default-specs-baseline-'))/'backend';BASE.mkdir()
manifest={}
shutil.copytree(ROOT/'backend/alembic',BASE/'alembic',ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
shutil.copytree(ROOT/'sql',BASE.parent/'sql')
for folder in ['app','tests']:
 shutil.copytree(ROOT/'backend'/folder,BASE/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
 for p in sorted((ROOT/'backend'/folder).rglob('*.py')):
  rel=str(p.relative_to(ROOT/'backend'));digest=hashlib.sha256(p.read_bytes()).hexdigest()
  assert hashlib.sha256((BASE/rel).read_bytes()).hexdigest()==digest
  manifest[rel]=digest
(OUT/'backend-source-manifest.json').write_text(json.dumps(manifest,indent=2))
# No task changes exist in backend; copying the exact app/tests isolates the
# pre-existing working tree from the new frontend default and selector.
runenv={**os.environ,'DATABASE_URL':'sqlite:///'+str(BASE/'default.db'),'ANALYTICS_DATABASE_URL':'sqlite:///'+str(BASE/'analytics.db'),'UPLOAD_DIR':str(BASE/'uploads'),'EXPORT_DIR':str(BASE/'exports'),'CLEAN_BACKGROUND_ENABLED':'false','LLM_ENABLED':'false','OPENCODE_API_KEY':''}
def run_backend(cwd,name):
 xml=OUT/(name+'.xml')
 with (OUT/(name+'.log')).open('w') as log:
  ret=subprocess.run([str(PYTHON),'-m','pytest',*[str(Path('tests')/f) for f in FILES],'-q','--junitxml='+str(xml)],cwd=cwd,env=runenv,stdout=log,stderr=subprocess.STDOUT).returncode
 root=ET.parse(xml).getroot();cases=root.findall('.//testcase')
 failures={c.attrib['classname']+'.'+c.attrib['name']:('error' if c.find('error') is not None else 'failed') for c in cases if c.find('failure') is not None or c.find('error') is not None}
 return {'exitCode':ret,'total':len(cases),'passed':sum(c.find('failure') is None and c.find('error') is None and c.find('skipped') is None for c in cases),'failures':failures}
result={'baseline':run_backend(BASE,'backend-baseline'),'candidate':run_backend(ROOT/'backend','backend-expanded')}
result['sameFailures']=result['baseline']['failures']==result['candidate']['failures']
# Verify the baseline is still identical after both runs; concurrent edits must fail.
result['concurrentSourceChanges']=[rel for rel,digest in manifest.items() if hashlib.sha256((ROOT/'backend'/rel).read_bytes()).hexdigest()!=digest]
result['testedBackendSourcesUnchanged']=not any(rel.startswith('app/') or rel in ['tests/conftest.py', *['tests/'+f for f in FILES]] for rel in result['concurrentSourceChanges'])
files=sorted((ROOT/'frontend/src').rglob('*.test.cjs'));failed=[]
with (OUT/'frontend-tests.log').open('w') as log:
 for f in files:
  log.write(str(f.relative_to(ROOT))+'\n');log.flush()
  if subprocess.run([NODE,str(f)],cwd=ROOT/'frontend',stdout=log,stderr=subprocess.STDOUT).returncode:failed.append(str(f.relative_to(ROOT)))
result['frontend']={'files':len(files),'failed':failed}
(OUT/'regression-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False,indent=2))
assert result['sameFailures'] and result['testedBackendSourcesUnchanged'] and not failed
