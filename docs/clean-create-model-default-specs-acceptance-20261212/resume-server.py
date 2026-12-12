"""Resume only a previously generated disposable QA database, preserving evidence."""
import os,sys,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-create-model-default-specs-20261212'));info=json.loads((OUT/'environment.json').read_text());RUNTIME=Path(info['runtime'])
assert RUNTIME.name.startswith('luotu-model-review-') and (RUNTIME/'main.db').is_file()
os.environ.update(DATABASE_URL=f'sqlite:///{RUNTIME}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{RUNTIME}/analytics.db',UPLOAD_DIR=str(RUNTIME/'uploads'),EXPORT_DIR=str(RUNTIME/'exports'),CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='disposable-model-review-acceptance')
sys.path.insert(0,str(ROOT/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.main import app
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from app.models.database import Base,engine
Base.metadata.create_all(engine)
from fastapi.responses import FileResponse,Response
DIST=OUT/'dist'
@app.middleware('http')
async def ui(request,call_next):
 if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
 if request.url.path=='/qa-product.svg':return Response('<svg xmlns="http://www.w3.org/2000/svg" width="280" height="280"><rect width="280" height="280" fill="#eef4ff"/><text x="45" y="145" font-size="24">QA XR Glasses</text></svg>',media_type='image/svg+xml')
 p=(DIST/request.url.path.lstrip('/')).resolve();return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST/'index.html')
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=int(os.environ.get('QA_PORT','8094')))
