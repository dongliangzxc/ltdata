"""Run current/full/selected baseline regression in disposable SQLite databases."""
import os, sys, tempfile, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/exchange-rates-20261212'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
if '--frontend' in sys.argv:
    failed=[];tests=sorted((ROOT/'frontend/src').rglob('*.test.cjs'))
    with (OUT/'frontend-tests.log').open('w') as log:
        for test in tests:
            log.write(str(test.relative_to(ROOT))+'\n');log.flush()
            if subprocess.run([NODE,str(test)],stdout=log,stderr=subprocess.STDOUT).returncode:failed.append(str(test.relative_to(ROOT)))
        log.write(f'FILES={len(tests)} FAILED={failed}\n')
    print({'files':len(tests),'failed':failed});sys.exit(bool(failed))
backend=Path(os.environ.get('QA_BACKEND',ROOT/'backend'));runtime=Path(tempfile.mkdtemp(prefix='luotu-monthly-fx-tests-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='')
sys.path[:0]=[str(backend),str(backend/'tests')];os.chdir(backend)
from app.models.database import Base,engine
from app.models import schemas
Base.metadata.create_all(engine)
import pytest
files=[a for a in sys.argv[1:] if not a.startswith('--')]
if not files:files=['tests/test_monthly_exchange_rates.py','tests/test_countries_api.py','tests/test_clean_currency_preview.py','tests/test_match_reviewed_payload.py']
name=os.environ.get('QA_TEST_NAME','backend-full' if '--full' in sys.argv else 'backend-tests')
sys.exit(pytest.main((['tests/'] if '--full' in sys.argv else files)+['-q','--tb=short','--junitxml='+str(OUT/(name+'.xml'))]))
