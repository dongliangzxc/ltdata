"""Start a disposable, loopback-only demo. All records are synthetic."""
import json
import os
import secrets
import sys
import tempfile
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = Path(os.environ['QA_OUTPUT_DIR']).resolve()
out.mkdir(parents=True, exist_ok=True)
run = Path(tempfile.mkdtemp(prefix="monitor-demo-"))
port = int(os.getenv("QA_PORT", "8321"))
for d in ["uploads", "exports"]:
    (run/d).mkdir()
os.environ.update(DATABASE_URL=f"sqlite:///{run}/main.db", ANALYTICS_DATABASE_URL=f"sqlite:///{run}/analytics.db",
                  UPLOAD_DIR=str(run/"uploads"), EXPORT_DIR=str(run/"exports"), SECRET_KEY=secrets.token_urlsafe(),
                  CLEAN_BACKGROUND_ENABLED="false", TRANSLATION_ENABLED="false", LLM_ENABLED="false", OPENCODE_API_KEY="")
sys.path.insert(0, str(root/'backend'))
import uvicorn
from fastapi.responses import FileResponse
from app.core.security import hash_password
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine, AnalyticsSession
from app.models.schemas import (Category, Country, BrandRecord, ModelRecord, ModelSpec, User, RawDataRecord,
    CleanedDataRecord, CleanJobRecord, CleanJobItemRecord, UploadFileRecord, MatchResult, HistoricalMapping)
from app.services.matcher import run_match
from app.services.publisher import run_publish
from app.main import app
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as conn:
    conn.exec_driver_sql("PRAGMA journal_mode=WAL")

def create_job(db, title, n):
    upload = UploadFileRecord(filename=title+'.xlsx', platform='jd', status='done', month_range='202612',
                              data_year=2026, data_month=12, row_count=n, country_code='CN')
    db.add(upload)
    db.flush()
    job = CleanJobRecord(task_name=title, category_code="monitor", dispatch_category_code="monitor", platform="jd",
        file_ids=[upload.id], status="done", source_scope={"month":202612}, row_in=n, row_out=n, row_filtered=0, row_duplicated=0)
    db.add(job)
    db.flush()
    return job

def add_row(db, job, sku, title, market='CN', qty=12, amount=14400):
    data = dict(platform='jd', month=202612, country_code=market, item_id=str(sku),
                item_url=f"https://example.invalid/{market}/{sku}", item_name='星川 '+title,
                brand_raw='星川', sales_qty=qty, sales_amount=amount, price=1200)
    raw = RawDataRecord(file_id=job.file_ids[0], **data)
    db.add(raw)
    db.flush()
    db.add(CleanedDataRecord(clean_job_id=job.id, raw_data_id=raw.id, **data))
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code='monitor', platform='jd'))
    return raw.id

password = secrets.token_urlsafe(9)
with SessionLocal() as db:
    db.add_all([Category(code="monitor", name="显示器"), Category(code="tablet", name="平板"),
                BrandRecord(brand_code='STAR', brand_name='星川', status="active")])
    for code, name, currency in [('CN','中国','CNY'),('DE','德国','EUR')]:
        db.add(Country(code=code, name_cn=name, currency_code=currency, region='overseas' if code=='DE' else 'domestic', is_active=1))
    for username, admin in [('demo',1), ('tablet',0)]:
        db.add(User(username=username, name='本地演示' if admin else '平板复核', hashed_password=hash_password(password),
                    is_admin=admin, is_active=1, permissions=["processing_workbench","data_management"],
                    category_permissions=[] if admin else ["tablet"]))
    models = {}
    for code, size, hz, res in [('M27Q',27,165,'2K'),('M27Q Pro',27,180,'2K'),('M32Q',32,165,'2K'),
                                ('U32K',32,144,'4K'),('S27Q',27,100,'2K')]:
        model = ModelRecord(category_code='monitor', brand_name='星川', brand_code='STAR',
                            model_code=code, model_name=code, status='active')
        db.add(model)
        db.flush()
        models[code] = model.id
        for key, val in [('尺寸',f'{size}英寸'),('刷新率',f'{hz}Hz'),('分辨率',res)]:
            db.add(ModelSpec(model_id=model.id, spec_name=key, spec_value=val))
    job = create_job(db, '显示器 · 12月辅助标注试点', 7)
    for sku, text in [(101,'M27Q Pro 27英寸 2K 180Hz 电竞显示器'),(102,'27英寸 2K 电竞显示器'),
                      (103,'M27Q 显示器支架 桌面升降款')]:
        rid = add_row(db, job, sku, text)
        db.add(MatchResult(clean_job_id=job.id, raw_data_id=rid, match_status="pending", brand_identified=1, matched_by="auto"))
    history_ids = []
    for sku, code, text in [(104,'M27Q','M32Q 32英寸 2K 165Hz 电竞显示器'),
                            (105,'U32K','U32K 31.5英寸 3840×2160 144Hz 设计显示器'),
                            (106,'M27Q','M27Q 27英寸 2K 240Hz 电竞显示器'),
                            (107,'M27Q','M27Q 27英寸 2K 原生165Hz 超频180Hz 竞速款')]:
        history_ids.append(add_row(db, job, sku, text))
        old = '星川 '+code+' 显示器'
        db.add(HistoricalMapping(platform='jd', item_id=str(sku), item_name=old, item_name_norm=old.upper(),
              year=2026, month_num=11, month='2026-11', model_text=code, model_code=code, model_id=models[code],
              category_code='monitor', match_key_type='item_id', raw_payload={'标题':old}, import_batch='demo'))
    db.commit()
    run_match(db, job.id, raw_data_ids=history_ids)
    results = db.query(MatchResult).filter(MatchResult.raw_data_id.in_(history_ids)).order_by(MatchResult.raw_data_id).all()
    assert [r.match_status for r in results] == ['disputed','matched','disputed','matched'], [(r.match_status,r.match_source) for r in results]
    job = create_job(db, '显示器 · 12月分市场报表样本', 3)
    for sku, market, code, qty, amount in [(201,'CN','M27Q',10,12000),(201,'DE','U32K',30,36000),(202,'CN','M32Q',5,None)]:
        rid = add_row(db, job, sku, code+' 显示器', market, qty, amount)
        db.add(MatchResult(clean_job_id=job.id, raw_data_id=rid, model_id=models[code], match_status='confirmed', matched_by='manual'))
    db.commit()
    with AnalyticsSession() as ad:
        assert run_publish(db, ad, job.id)['published_count'] == 3

dist = (root/'frontend/dist').resolve()
assert (dist/'index.html').exists()

@app.middleware("http")
async def ui(request, call_next):
    if request.url.path.startswith("/api/") or request.url.path == '/health':
        return await call_next(request)
    file = (dist/request.url.path.lstrip('/')).resolve()
    return FileResponse(file if file.is_relative_to(dist) and file.is_file() else dist/'index.html')

url = f"http://127.0.0.1:{port}"
(run/'login.txt').write_text(f"{url}/match?job_id=1\n本地演示账号 demo\n临时密码 {password}\n")
(run/'login.txt').chmod(0o600)
(out/'environment.json').write_text(json.dumps(dict(url=url, runtime=str(run))))
uvicorn.run(app, host='127.0.0.1', port=port)
