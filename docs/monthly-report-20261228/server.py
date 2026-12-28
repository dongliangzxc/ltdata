"""Start a loopback-only, disposable QA instance."""
import json
import os
from pathlib import Path
import secrets
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/monthly-report-20261228'
OUT.mkdir(exist_ok=True, parents=True)
TMP = Path(tempfile.mkdtemp(prefix='luotu-report-qa-'))
PORT = int(os.getenv("QA_PORT", "8147"))
os.environ.update(DATABASE_URL=f'sqlite:///{TMP}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{TMP}/analytics.db',
                  UPLOAD_DIR=str(TMP/'uploads'), EXPORT_DIR=str(TMP/'exports'), SECRET_KEY=secrets.token_hex(32),
                  CLEAN_BACKGROUND_ENABLED='false', LLM_ENABLED='false', TRANSLATION_ENABLED='false', OPENCODE_API_KEY='')
sys.path.insert(0, str(ROOT/'backend'))
from passlib.context import CryptContext
from app.core import security
security.pwd_context = CryptContext(schemes=['pbkdf2_sha256'])
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
from app.main import app
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine, AnalyticsSession
from tests.monthly_report_fixtures import seed
from fastapi.responses import FileResponse
import uvicorn

Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with SessionLocal() as db, AnalyticsSession() as analytics:
    seed(db, analytics, security.hash_password('MonthlyQA123!'))

DIST = (OUT/'frontend-dist').resolve()

@app.middleware("http")
async def ui(request, call_next):
    if request.url.path.startswith('/api/') or request.url.path == '/health':
        return await call_next(request)
    p = (DIST / request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST) and p.is_file() else DIST/'index.html')

(OUT/'environment.json').write_text(json.dumps(dict(runtime=str(TMP), url=f'http://127.0.0.1:{PORT}')))
uvicorn.run(app, host='127.0.0.1', port=PORT)
