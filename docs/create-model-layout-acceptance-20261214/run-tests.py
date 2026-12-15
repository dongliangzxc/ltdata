"""Run all front-end tests and affected backend suites in disposable storage."""
import hashlib,json,os,subprocess,tempfile,xml.etree.ElementTree as ET
from pathlib import Path
WORKSPACE=Path(__file__).resolve().parents[2];ROOT=Path(os.environ.get('QA_SOURCE_ROOT',WORKSPACE));OUT=Path(os.environ.get('QA_OUTPUT_DIR',WORKSPACE/'outputs/create-model-layout-20261214'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','node');PY=WORKSPACE/'backend/.venv/bin/python'
FILES=['test_models_api_category.py','test_models_api_permissions.py','test_models_status_operator.py','test_model_review.py','test_clean_api.py','test_match_api.py','test_match_series_filter.py','test_metadata_api.py','test_metadata_sort_order.py','test_brands_api.py','test_brands_api_permissions.py','test_metadata_spec_syncer.py','test_batch_review_confirm.py','test_clean_supplement.py']
manifest={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'backend/app').rglob('*.py')}
(OUT/'backend-source-manifest.json').write_text(json.dumps(manifest,indent=2))
results=[]
with (OUT/'frontend-tests.log').open('w') as log:
 for p in sorted((ROOT/'frontend/src').rglob('*.test.cjs')):
  log.write(str(p.relative_to(ROOT))+'\n');log.flush();r=subprocess.run([NODE,str(p)],cwd=ROOT/'frontend',stdout=log,stderr=subprocess.STDOUT)
  results.append({'file':str(p.relative_to(ROOT)),'exit':r.returncode})
(OUT/'frontend-tests.json').write_text(json.dumps(results,indent=2))
with (OUT/'backend-tests.log').open('w') as log:
 r=subprocess.run([str(PY),str(WORKSPACE/'docs/overseas-fuzzy-acceptance-20261213/run-tests.py'),str(ROOT/'backend'),str(OUT/'backend-tests.xml'),*[str(Path('tests')/f) for f in FILES]],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
cases=ET.parse(OUT/'backend-tests.xml').getroot().findall('.//testcase');failed=[c.attrib for c in cases if c.find('failure') is not None or c.find('error') is not None]
report={'frontend':{'files':len(results),'failed':[x for x in results if x['exit']]},'backend':{'files':FILES,'tests':len(cases),'failed':failed,'exit':r.returncode},'backendChangedDuringRun':[name for name,digest in manifest.items() if hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]}
(OUT/'test-summary.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps(report,ensure_ascii=False,indent=2))
raise SystemExit(bool(report['frontend']['failed'] or failed or report['backendChangedDuringRun']))
