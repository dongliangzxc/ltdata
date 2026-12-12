"""Real application on disposable SQLite DBs; no production connections or writes."""
import os, sys, json, tempfile
from pathlib import Path
ROOT = Path(os.environ.get('QA_SOURCE_ROOT',Path(__file__).resolve().parents[2]))
OUT = Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/clean-model-autosave-20261212')))
OUT.mkdir(parents=True,exist_ok=True)
PORT = int(os.environ.get('QA_PORT','8093'))
info=json.loads((OUT/'environment.json').read_text())
RUNTIME=Path(info['runtime'])
assert RUNTIME.name.startswith('luotu-clean-model-autosave-qa-') and RUNTIME.is_dir()
ids=info['ids']
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db', UPLOAD_DIR=str(RUNTIME/'uploads'), EXPORT_DIR=str(RUNTIME/'exports'), CLEAN_BACKGROUND_ENABLED='false', TRANSLATION_ENABLED='false', LLM_ENABLED='false', OPENCODE_API_KEY='', SECRET_KEY='disposable-series-display-test')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context = CryptContext(schemes=['pbkdf2_sha256'])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import User, Category, Country, BrandRecord, ModelRecord, ModelSpec, MetadataSpec, UploadFileRecord, RawDataRecord, CleanJobRecord, CleanJobItemRecord, CleanedDataRecord, MatchResult, MatchResultCandidate, MatchResultAttr, FilteredItem
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.main import app
from fastapi.responses import FileResponse
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
DIST=Path(os.environ.get('QA_DIST',str(ROOT/'frontend/dist')))
@app.middleware('http')
async def ui(request,call_next):
    if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
    p=(DIST/request.url.path.lstrip('/')).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=PORT)
