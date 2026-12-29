"""Local-only FastAPI/SQLite fixture for the history regression."""
import os, sys, json, tempfile
from pathlib import Path
root = Path(__file__).resolve().parents[2]
out = Path(os.environ.get("QA_OUTPUT_DIR", root/"outputs/history-placeholder-20261229")).resolve()
run = Path(tempfile.mkdtemp(prefix="history-air-"))
port = int(os.getenv("QA_PORT", "8279"))
os.environ.update(DATABASE_URL=f"sqlite:///{run}/main.db", ANALYTICS_DATABASE_URL=f"sqlite:///{run}/analytics.db",
                  UPLOAD_DIR=str(run/"uploads"), EXPORT_DIR=str(run/"exports"), SECRET_KEY="local-air-history-testing",
                  CLEAN_BACKGROUND_ENABLED="false", TRANSLATION_ENABLED="false", LLM_ENABLED="false", OPENCODE_API_KEY="")
for d in ["uploads","exports"]:
    (run/d).mkdir()
sys.path.insert(0,str(root/'backend'))
import uvicorn
from fastapi.responses import FileResponse
from passlib.context import CryptContext
from openpyxl import Workbook
from app.core import security
security.pwd_context = CryptContext(schemes=["pbkdf2_sha256"])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import (Category, Country, BrandRecord, ModelRecord, User, RawDataRecord,
                               CleanedDataRecord, CleanJobRecord, CleanJobItemRecord, UploadFileRecord, MatchResult)
from app.main import app
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as conn:
    conn.exec_driver_sql("PRAGMA journal_mode=WAL")
with SessionLocal() as db:
    db.add_all([Category(code="air",name="空净"),Category(code="tablet",name="平板"),
                Country(code="MY", name_cn="马来西亚", currency_code="MYR", region="overseas",is_active=1)])
    for username, admin in [('audit_admin',1),('audit_tablet',0)]:
        db.add(User(username=username,name=username,hashed_password=security.hash_password('LocalAudit123!'),
                    is_admin=admin,is_active=1,permissions=["processing_workbench","data_management"],
                    category_permissions=[] if admin else ["tablet"]))
    for b in ["AUDIT","OTHERQA","SETBRAND"]:
        db.add(BrandRecord(brand_code=b,brand_name=b,status="active"))
    for brand,code,series in [('AUDIT','无','A'),('AUDIT','无','B'),('OTHERQA','无',None),
                              ('AUDIT','REAL','A'),('AUDIT','REAL','B'),('AUDIT','AIR900',None)]:
        db.add(ModelRecord(category_code="air",brand_code=brand,series=series,model_code=code,model_name=code))
    upload=UploadFileRecord(filename='test.xlsx',platform='shopee',status='done',month_range='202604',
                            data_year=2026,data_month=4,row_count=3,country_code='MY')
    db.add(upload); db.flush()
    job=CleanJobRecord(task_name="海外空净复核",category_code="air",dispatch_category_code="air",platform="shopee",
                       file_ids=[upload.id],status="failed",source_scope={"month":202604},row_in=3,row_out=3,row_filtered=0,row_duplicated=0)
    db.add(job);db.flush()
    for i in [277,278,279]:
        url=f"https://shopee.com.my/product/20001/{123450+i}"
        values=dict(platform="shopee",month=202604 if i!=279 else 202605,country_code="MY",item_id=str(123450+i),
                    item_name=f"空气净化器 {i}",item_url=url,sales_qty=2,price=120)
        rd=RawDataRecord(file_id=upload.id,**values)
        db.add(rd);db.flush()
        db.add(CleanedDataRecord(clean_job_id=job.id, raw_data_id=rd.id,**values))
        db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=rd.id,category_code='air',platform='shopee'))
        db.add(MatchResult(clean_job_id=job.id,raw_data_id=rd.id,match_status='pending',brand_identified=0,matched_by='auto'))
    db.commit()
for name, rows in [('空净补录', [(278,'AIR900','无'),(279,'REAL','无'),(280,'待补','待补')]),
                   ('空净附表', [(601,'无','待补')])]:
    book=Workbook()
    book.active.append(['年','月','商场','品类码','标题','网址','品牌码','品牌','型号码','型号','销量'])
    for i,code,model in rows:
        book.active.append([2026,3,"虾皮","air",f"空气净化器 {i}",f"https://shopee.com.my/product/20001/{123450+i}","AUDIT","AUDIT",code,model,2])
    book.save(out/(name+'.xlsx'))
dist=(out/'dist').resolve()
assert (dist/'index.html').exists()
@app.middleware("http")
async def ui(request, call_next):
    if request.url.path.startswith("/api/") or request.url.path == '/health':
        return await call_next(request)
    file=(dist/request.url.path.lstrip('/')).resolve()
    return FileResponse(file if file.is_relative_to(dist) and file.is_file() else dist/'index.html')
(out/'environment.json').write_text(json.dumps(dict(url=f"http://127.0.0.1:{port}",runtime=str(run))))
uvicorn.run(app,host='127.0.0.1',port=port)
