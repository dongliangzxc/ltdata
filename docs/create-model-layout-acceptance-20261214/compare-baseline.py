"""Recheck observed failures with the pre-task component and unchanged backend."""
import hashlib,json,os,shutil,subprocess,xml.etree.ElementTree as ET
from pathlib import Path
WORKSPACE=Path(__file__).resolve().parents[2];ROOT=Path(os.environ.get('QA_SOURCE_ROOT',WORKSPACE));OUT=Path(os.environ.get('QA_OUTPUT_DIR',WORKSPACE/'outputs/create-model-layout-20261214'));BASE=OUT/'baseline';BASE.mkdir(exist_ok=True)
for folder in ['backend/app','backend/tests','backend/alembic','sql','frontend/src','frontend/scripts']:
 shutil.copytree(ROOT/folder,BASE/folder,dirs_exist_ok=True,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
(BASE/'docs').mkdir(exist_ok=True)
for name in ['使用手册.md','快手数据操作指南.md']:shutil.copy2(ROOT/'docs'/name,BASE/'docs'/name)
link=BASE/'frontend/node_modules'
if not link.exists():link.symlink_to(WORKSPACE/'frontend/node_modules',target_is_directory=True)
shutil.copy2(WORKSPACE/'outputs/create-model-layout-20261214/CreateModelModal.before.tsx',BASE/'frontend/src/components/CreateModelModal.tsx')
manifest=json.loads((OUT/'backend-source-manifest.json').read_text())
changed=[name for name,digest in manifest.items() if hashlib.sha256((BASE/name).read_bytes()).hexdigest()!=digest]
assert not changed, changed
frontFile=OUT/'frontend-final.json' if (OUT/'frontend-final.json').exists() else OUT/'frontend-tests.json'
failed=[{**r,'file':r['file'] if r['file'].startswith('frontend/') else 'frontend/'+r['file']} for r in json.loads(frontFile.read_text()) if r['exit']]
front=[]
with (OUT/'layout-before.log').open('w') as log:
 layoutBefore=subprocess.run([os.environ.get('QA_NODE','node'),str(BASE/'frontend/src/components/CreateModelModal.layout.test.cjs')],cwd=BASE/'frontend',stdout=log,stderr=subprocess.STDOUT).returncode
assert layoutBefore != 0, 'Old layout should fail the new field order regression'
with (OUT/'frontend-baseline.log').open('w') as log:
 for case in failed:
  code=subprocess.run([os.environ.get('QA_NODE','node'),str(BASE/case['file'])],cwd=BASE/'frontend',stdout=log,stderr=subprocess.STDOUT).returncode
  front.append({'file':case['file'],'candidateExit':case['exit'],'baselineExit':code})
xml=ET.parse(OUT/'backend-tests.xml').getroot()
cases=[c for c in xml.findall('.//testcase') if c.find('failure') is not None or c.find('error') is not None]
selectors=['tests/'+c.attrib['classname'].removeprefix('tests.').replace('.','/')+'.py::'+c.attrib['name'] for c in cases]
with (OUT/'backend-baseline.log').open('w') as log:
 subprocess.run([str(WORKSPACE/'backend/.venv/bin/python'),str(WORKSPACE/'docs/overseas-fuzzy-acceptance-20261213/run-tests.py'),str(BASE/'backend'),str(OUT/'backend-baseline.xml'),*selectors],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
def failureKeys(root):return sorted(c.attrib['classname']+'.'+c.attrib['name'] for c in root.findall('.//testcase') if c.find('failure') is not None or c.find('error') is not None)
baseXML=ET.parse(OUT/'backend-baseline.xml').getroot()
report={'layoutRegressionFailsBefore':layoutBefore != 0,'frontend':front,'backendFailureCount':len(cases),'backendSameFailures':failureKeys(xml)==failureKeys(baseXML),'backendAppMatchesCandidate':not changed,'frontendSameFailures':all(c['candidateExit']==c['baselineExit'] for c in front)}
(OUT/'baseline-comparison.json').write_text(json.dumps(report,indent=2));print(json.dumps(report,indent=2));assert report['backendSameFailures'] and report['frontendSameFailures']
