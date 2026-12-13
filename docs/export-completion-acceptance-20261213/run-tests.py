"""Re-runnable frontend suite + related/full backend in disposable databases."""
import os,sys,tempfile,subprocess,json
from pathlib import Path
ROOT=Path(os.environ.get('QA_SOURCE_ROOT',Path(__file__).resolve().parents[2]));OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/export-completion-20261213'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
if '--frontend' in sys.argv:
 failed=[];tests=sorted((ROOT/'frontend/src').rglob('*.test.cjs'))
 with (OUT/'frontend-tests.log').open('w') as log:
  for test in tests:
   log.write(str(test.relative_to(ROOT))+'\n');log.flush()
   if subprocess.run([NODE,str(test)],stdout=log,stderr=subprocess.STDOUT).returncode:failed.append(str(test.relative_to(ROOT)))
  log.write(f'FILES={len(tests)} FAILED={failed}\n')
 print({'files':len(tests),'failed':failed});sys.exit(bool(failed))
backend=Path(os.environ.get('QA_BACKEND',ROOT/'backend'));runtime=Path(tempfile.mkdtemp(prefix='luotu-model-autosave-tests-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='')
sys.path[:0]=[str(backend),str(backend/'tests')];os.chdir(backend)
from app.models.database import Base,engine
from app.models import schemas
Base.metadata.create_all(engine)
files=['test_match_bulk_correction.py','test_dispatch_export_permissions.py','test_dispatch_export_api.py','test_export_completion.py','test_match_api.py','test_model_review.py','test_batch_review_confirm.py','test_match_series_filter.py','test_match_transfer.py','test_models_api_category.py','test_models_api_permissions.py','test_match_results_global.py','test_match_reviewed_payload.py','test_match_reviewed_summary.py','test_ai_match_confirmation.py','test_auth_downloads.py','test_dispute_review.py','test_ignore.py','test_publisher.py','test_publisher_batches.py','test_publish_permissions.py','test_export_api.py','test_exporter.py','test_match_search_counts.py','test_filtered_items_sort.py']
import pytest
name='backend-full' if '--full' in sys.argv else 'completion-tests' if '--completion' in sys.argv else 'backend-tests'
sys.exit(pytest.main((['tests/'] if '--full' in sys.argv else ['tests/test_export_completion.py'] if '--completion' in sys.argv else ['tests/'+f for f in files])+['-q','--tb=short','--junitxml='+str(OUT/(name+'.xml'))]))
