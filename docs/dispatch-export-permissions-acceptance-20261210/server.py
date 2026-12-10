"""Disposable DB/files/accounts with built UI and the real application APIs."""
import json
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("QA_OUTPUT_DIR", str(ROOT / "outputs/dispatch-export-permissions-20261210")))
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME = Path(tempfile.mkdtemp(prefix="luotu-dispatch-grants-"))
PORT = int(os.environ.get("QA_PORT", "8093"))
os.environ.update(DATABASE_URL=f"sqlite:///{RUNTIME}/main.db", ANALYTICS_DATABASE_URL=f"sqlite:///{RUNTIME}/analytics.db",
                  UPLOAD_DIR=str(RUNTIME / "uploads"), EXPORT_DIR=str(RUNTIME / "exports"),
                  SECRET_KEY="isolated-dispatch-grants-only", CLEAN_BACKGROUND_ENABLED="false",
                  LLM_ENABLED="false", TRANSLATION_ENABLED="false", OPENCODE_API_KEY="")
sys.path.insert(0, os.environ.get("QA_BACKEND_DIR", str(ROOT / "backend")))
from app.core import security
from passlib.context import CryptContext
security.pwd_context = CryptContext(schemes=["pbkdf2_sha256"])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import Category, Country, User, UploadFileRecord, RawDataRecord, DispatchBatch, DispatchItem, DispatchRule, WorkbenchExportJob, UploadDownloadJob
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
from app.main import app
from app.api import workbench_api
workbench_api._EXPORT_DIR = RUNTIME / "exports"  # container path /app/exports replaced only in QA
from fastapi.responses import FileResponse
import openpyxl

Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:
    c.exec_driver_sql("PRAGMA journal_mode=WAL")
ids = {}
with SessionLocal() as db:
    for name, admin, perms, active in [
        ("grant_admin", 1, [], 1), ("grant_reader", 0, ["data_management", "product_management", "processing_workbench"], 1),
        ("grant_denied", 0, ["data_management"], 1), ("grant_no_directory", 0, [], 1),
        ("grant_disabled", 0, ["data_management"], 0),
    ]:
        u = User(username=name, name=name, hashed_password=security.hash_password("LocalAudit123!"),
                 is_admin=admin, is_active=active, permissions=perms, category_permissions=[],
                 dispatch_export_categories=["headphone"] if name == "grant_no_directory" else None)
        db.add(u); db.flush(); ids[name] = u.id
    db.add_all([Category(code="headphone", name="耳机", sort_order=1), Category(code="speaker", name="音箱", sort_order=2),
                Country(code="CN", name_cn="中国", currency_code="CNY", region="domestic", is_active=1)])
    for period in ["month", "week"]:
        upload = UploadFileRecord(filename=f"隔离授权验收-{period}.xlsx", status="done", platform="jd", period_type=period, row_count=2)
        db.add(upload); db.flush()
        batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
        db.add(batch); db.flush(); ids[f"batch_{period}"] = batch.id
        for code in ["headphone", "speaker"]:
            raw = RawDataRecord(file_id=upload.id, platform="jd", month=202612, week_of_month=1 if period == "week" else 0,
                                item_id=f"{period}-{code}", item_name=f"授权验收-{period}-{code}", sales_qty=2, price=100, sales_amount=200)
            db.add(raw); db.flush(); db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code=code))
        db.add(DispatchRule(category_code="headphone", platform="jd", field="item_name", match_type="contains", value="headphone", priority=1, is_active=1))
    for key, cats in [("mixed", ["headphone", "speaker"]), ("legacy", None)]:
        params = {"export_source": "dispatch"}
        if cats: params["allowed_category_codes"] = cats
        job = WorkbenchExportJob(status="done", progress=100, params=params, filename=f"分发结果_{key}.xlsx", file_token=f"qa-{key}")
        db.add(job); db.flush(); ids[key] = job.id
        book = openpyxl.Workbook(); book.active.append(["QA", key]); book.save(RUNTIME / "exports" / f"qa-{key}_{job.filename}")
    # Native downloads in shared modules must continue to function.
    for key, filename in [("workbench", "分析数据_qa.xlsx"), ("analytics", "看板汇总_qa.xlsx")]:
        job = WorkbenchExportJob(status="done", filename=filename, file_token=f"qa-{key}")
        db.add(job); db.flush(); ids[key] = job.id
        book = openpyxl.Workbook(); book.active.append(["QA", key]); book.save(RUNTIME / "exports" / f"qa-{key}_{filename}")
    db.add(UploadDownloadJob(file_id=upload.id, status="done", filename="qa-original.xlsx", download_token="qa-original"))
    book = openpyxl.Workbook(); book.active.append(["QA", "original"]); book.save(RUNTIME / "uploads" / upload.filename)
    db.commit()
    ids["upload_download"] = db.query(UploadDownloadJob).first().id

DIST = Path(os.environ.get("QA_DIST", str(OUT / "frontend-dist")))
@app.middleware("http")
async def ui(request, call_next):
    if request.url.path.startswith("/api/") or request.url.path == "/health":
        return await call_next(request)
    p = (DIST / request.url.path.lstrip("/")).resolve()
    return FileResponse(p if p.is_relative_to(DIST.resolve()) and p.is_file() else DIST / "index.html")

(OUT / "environment.json").write_text(json.dumps({"url": f"http://127.0.0.1:{PORT}", "runtime": str(RUNTIME), "ids": ids,
    "differences": ["独立临时SQLite主库/分析库，正式环境为MySQL", "仅测试进程采用PBKDF2哈希", "工作台容器路径/app/exports替换为本次临时导出目录", "关闭统计预热、后台清洗、翻译与LLM；业务接口与导出线程真实执行"]}, ensure_ascii=False, indent=2))
import uvicorn
uvicorn.run(app, host="127.0.0.1", port=PORT)
