"""Run backend pytest in disposable SQLite databases, never the default MySQL."""
import os, sys, tempfile
from pathlib import Path
root=Path(__file__).resolve().parents[2]
out=Path(os.environ.get('QA_OUTPUT_DIR',root/'outputs/export-history-20261224'))
out.mkdir(parents=True,exist_ok=True)
runtime=Path(tempfile.mkdtemp(prefix='luotu-history-tests-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='')
os.chdir(root/'backend');sys.path.insert(0,str(root/'backend'))
import pytest
targets = sys.argv[1:] or ['tests/']
raise SystemExit(pytest.main([*targets,'-q','--tb=short','--junitxml='+str(out/'backend-full.xml')]))
