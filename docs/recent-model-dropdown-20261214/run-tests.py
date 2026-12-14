"""Reproducible pytest run using disposable DBs and independent storage."""
import os
import sys
import tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[2]
backend = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else root / 'backend'
report = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else root / 'outputs/interference-ui-release-20261213/backend-full.xml'
runtime = Path(tempfile.mkdtemp(prefix='luotu-interference-ui-tests-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db', UPLOAD_DIR=str(runtime/'uploads'), EXPORT_DIR=str(runtime/'exports'), CLEAN_BACKGROUND_ENABLED='false', TRANSLATION_ENABLED='false', LLM_ENABLED='false', OPENCODE_API_KEY='')
sys.path[:0] = [str(backend), str(backend / 'tests')]; os.chdir(backend)
from app.models.database import Base, engine
from app.models import schemas
Base.metadata.create_all(engine)
import pytest
sys.exit(pytest.main((sys.argv[3:] or ['tests/']) + ['-q', '--tb=short', '--junitxml=' + str(report)]))
