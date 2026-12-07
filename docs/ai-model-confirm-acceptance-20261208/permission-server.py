"""Current code, same disposable acceptance DB; no model calls in this server."""
import os,sys,json,tempfile,sqlite3
from pathlib import Path
out=Path(__file__).resolve().parent;root=out.parents[1];env=json.loads((out/'environment.json').read_text());runtime=Path(env['runtime']).resolve()
assert str(runtime).startswith(str(Path(tempfile.gettempdir()).resolve())) and runtime.name.startswith('luotu-')
db=sqlite3.connect(runtime/'main.db');db.row_factory=sqlite3.Row
if not db.execute("SELECT id FROM users WHERE username='audit_projector'").fetchone():
 row=dict(db.execute("SELECT * FROM users WHERE username='audit_tablet'").fetchone());row.pop('id');row.update(username='audit_projector',category_permissions='["projector"]')
 db.execute('INSERT INTO users ('+','.join(row)+') VALUES ('+','.join('?' for _ in row)+')',list(row.values()));db.commit()
db.close()
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),SECRET_KEY='disposable-model-review-acceptance',CLEAN_BACKGROUND_ENABLED='false',LLM_ENABLED='false',OPENCODE_API_KEY='')
sys.path.insert(0,str(root/'backend'))
from app.core import security
from passlib.context import CryptContext
security.pwd_context=CryptContext(schemes=['pbkdf2_sha256'])
from app.main import app
from app.api import stats_api
stats_api.start_progress_background_refresher=lambda:None
from fastapi.responses import FileResponse
DIST=root/'frontend/dist'
@app.middleware('http')
async def preview_ui(request,call_next):
 if request.url.path.startswith('/api/') or request.url.path=='/health':return await call_next(request)
 candidate=(DIST/request.url.path.lstrip('/')).resolve()
 return FileResponse(candidate if candidate.is_relative_to(DIST.resolve()) and candidate.is_file() else DIST/'index.html')
(out/'permission-environment.json').write_text(json.dumps({'url':'http://127.0.0.1:8058','runtime':str(runtime),'model_enabled':False},indent=2))
import uvicorn
uvicorn.run(app,host='127.0.0.1',port=8058)
