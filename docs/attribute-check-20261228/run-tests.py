"""Run any subset or the full suite against temporary databases."""
import os, sys, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[2]
backend = Path(os.environ.get('QA_BACKEND',root/'backend'))
runtime = Path(tempfile.mkdtemp(prefix='luotu-check-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='')
sys.path[:0]=[str(backend),str(backend/'tests')]
os.chdir(backend)
from app.models.database import Base,engine
from app.models import schemas
Base.metadata.create_all(engine)
import pytest
sys.exit(pytest.main((sys.argv[1:] or ['tests/'])+['-q','--tb=short']))
