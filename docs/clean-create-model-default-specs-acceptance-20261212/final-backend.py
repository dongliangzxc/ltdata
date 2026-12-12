"""Verify the final working-tree snapshot after concurrent unrelated edits."""
import hashlib,json,os,shutil,subprocess,tempfile,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-create-model-default-specs-20261212'))
BASE=Path(tempfile.mkdtemp(prefix='luotu-default-specs-final-'))/'backend';BASE.mkdir()
for folder in ['app','tests','alembic']:shutil.copytree(ROOT/'backend'/folder,BASE/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
shutil.copytree(ROOT/'sql',BASE.parent/'sql')
files=['test_models_api_category.py','test_models_api_permissions.py','test_models_status_operator.py','test_model_review.py','test_clean_api.py','test_match_series_filter.py','test_metadata_api.py','test_match_api.py','test_brands_api.py','test_brands_api_permissions.py','test_metadata_spec_syncer.py']
manifest={str(p.relative_to(BASE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in BASE.rglob('*.py')}
(OUT/'final-backend-source-manifest.json').write_text(json.dumps(manifest,indent=2))
env={**os.environ,'DATABASE_URL':'sqlite:///'+str(BASE/'default.db'),'ANALYTICS_DATABASE_URL':'sqlite:///'+str(BASE/'analytics.db'),'UPLOAD_DIR':str(BASE/'uploads'),'EXPORT_DIR':str(BASE/'exports'),'CLEAN_BACKGROUND_ENABLED':'false','LLM_ENABLED':'false','OPENCODE_API_KEY':''}
with (OUT/'backend-final.log').open('w') as log:
 r=subprocess.run([str(ROOT/'backend/.venv/bin/python'),'-m','pytest',*['tests/'+f for f in files],'-q','--junitxml='+str(OUT/'backend-final.xml')],cwd=BASE,env=env,stdout=log,stderr=subprocess.STDOUT)
cases=ET.parse(OUT/'backend-final.xml').getroot().findall('.//testcase')
failures={c.attrib['classname']+'.'+c.attrib['name']:'failed' for c in cases if c.find('failure') is not None or c.find('error') is not None}
original=json.loads((OUT/'final-regression-review.json').read_text())
changed=[rel for rel,h in manifest.items() if rel.startswith('app/') or rel in ['tests/conftest.py',*['tests/'+f for f in files]] if not (ROOT/'backend'/rel).exists() or hashlib.sha256((ROOT/'backend'/rel).read_bytes()).hexdigest()!=h]
result={'total':len(cases),'passed':sum(c.find('failure') is None and c.find('error') is None and c.find('skipped') is None for c in cases),'failures':failures,'newFailuresComparedToBaseline':sorted(set(failures)-set(original['baseline']['failures'])),'changedTestedDependenciesAfterSnapshot':changed,'exitCode':r.returncode}
(OUT/'final-backend-result.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False,indent=2))
assert not result['newFailuresComparedToBaseline'] and not changed
