"""Disposable real-API acceptance server. Never opens the business database."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("QA_OUTPUT_DIR", str(ROOT / "outputs/spec-order-20261212")))
OUT.mkdir(parents=True, exist_ok=True)
RUNTIME = Path(tempfile.mkdtemp(prefix="luotu-model-review-"))
os.environ.update(DATABASE_URL=f"sqlite:///{RUNTIME / 'main.db'}",
                  ANALYTICS_DATABASE_URL=f"sqlite:///{RUNTIME / 'analytics.db'}",
                  UPLOAD_DIR=str(RUNTIME / "uploads"), EXPORT_DIR=str(RUNTIME / "exports"),
                  CLEAN_BACKGROUND_ENABLED="false", TRANSLATION_ENABLED="false",
                  SECRET_KEY="disposable-model-review-acceptance")
sys.path.insert(0, os.environ.get('QA_BACKEND_ROOT', str(ROOT / "backend")))
os.environ["LLM_ENABLED"]="false"
os.environ["OPENCODE_API_KEY"]=""
from passlib.context import CryptContext
from app.core import security
security.pwd_context = CryptContext(schemes=["pbkdf2_sha256"])
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import (
    User, Category, Country, BrandRecord, BrandAlias, CategoryExtraField, MetadataSpec, ModelRecord, ModelSpec,
    UploadFileRecord, CleanJobRecord, RawDataRecord, CleanedDataRecord, CleanJobItemRecord, MatchResult, MatchResultCandidate, CleanTaskRun,
)
from app.main import app
from app.api import stats_api
stats_api.start_progress_background_refresher = lambda: None
from fastapi.responses import FileResponse
import uvicorn

Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
for directory in ["uploads", "exports"]:
    (RUNTIME / directory).mkdir(exist_ok=True)
with engine.connect() as connection:
    connection.exec_driver_sql("PRAGMA journal_mode=WAL")

ids = {}
with SessionLocal() as db:
    for username, admin, permissions, categories in [
        ("audit_admin", 1, [], []),
        ("audit_tablet", 0, ["processing_workbench", "product_management", "data_management"], ["tablet"]),
        ("audit_processor", 0, ["processing_workbench"], ["tablet"]),
        ("audit_none", 0, [], ["tablet"]),
    ]:
        db.add(User(username=username, name=username, hashed_password=security.hash_password("LocalAudit123!"),
                    is_active=1, is_admin=admin, permissions=permissions, category_permissions=categories))
    db.add_all([Category(code="tablet", name="智能平板"), Category(code="projector", name="投影"),
                Category(code="headphone", name="耳机"), Category(code="vrar", name="XR和智能眼镜"), Category(code="regression_category", name="新增验收品类"), Country(code="CN", name_cn="中国", currency_code="CNY", region="domestic", is_active=1),
                BrandRecord(brand_code="AUDIT", brand_name="验收品牌", status="active"), BrandAlias(alias_name="验收品牌", brand_code="AUDIT"),
                CategoryExtraField(category_code="tablet", field_key="series", field_label="产品系列", required=1),
                MetadataSpec(category_code="tablet", spec_name="屏幕尺寸", spec_type="数值型", required=1, decimal_places=1),
                MetadataSpec(category_code="tablet", spec_name="处理器", spec_type="文本型", required=1),
                MetadataSpec(category_code="tablet", spec_name="屏幕类型", spec_type="枚举型", spec_values="LCD,OLED", required=0),
                MetadataSpec(category_code="projector", spec_name="亮度", spec_type="数值型", required=1, decimal_places=0), MetadataSpec(category_code="vrar", spec_name="产品类型", spec_type="文本型", required=1), MetadataSpec(category_code="regression_category", spec_name="必填参数", spec_type="文本型", required=1)])
    db.flush()
    models = {}
    for category, code, series, full in [("tablet", "8+128G", "待补系列", False), ("tablet", "8+256G", "完整系列", True),
                                       ("projector", "P1", None, False), ("projector", "P2", None, True),
                                       ("headphone", "H1", None, True), ("vrar", "X1", None, False), ("vrar", "X2", None, True), ("regression_category", "G1", None, False)]:
        model = ModelRecord(category_code=category, brand_code="AUDIT", brand_name="验收品牌", model_code=code,
                            series=series, model_name=f"验收{series or code}", status="active")
        db.add(model); db.flush()
        models[category + ("_full" if full else "_empty")] = model.id
        if full and category == "tablet":
            db.add_all([ModelSpec(model_id=model.id, spec_name="屏幕尺寸", spec_value="11"), ModelSpec(model_id=model.id, spec_name="处理器", spec_value="验收芯片")])
        if full and category == "projector":
            db.add(ModelSpec(model_id=model.id, spec_name="亮度", spec_value="2000"))
        if full and category == "vrar":
            db.add(ModelSpec(model_id=model.id, spec_name="产品类型", spec_value="智能眼镜"))
    for key, category, statuses in [
        ("main", "tablet", ["pending", "pending", "pending", "text_only", "confirmed", "matched", "pending", "ignored", "pending", "pending"]),
        ("shared", "tablet", ["pending"]), ("projector", "projector", ["pending", "pending"]),
        ("headphone", "headphone", ["pending", "matched"]), ("xr", "vrar", ["pending", "pending"]), ("generic", "regression_category", ["pending"]), ("busy", "tablet", ["pending"]),
    ]:
        upload = UploadFileRecord(filename=f"audit-{key}.csv", platform="jd", status="done", month_range="202611", data_year=2026, data_month=11, row_count=len(statuses), country_code="CN")
        db.add(upload); db.flush()
        job = CleanJobRecord(task_name=f"验收-{key}", category_code=category, dispatch_category_code=category,
                             platform="jd", file_ids=[upload.id], status="reviewing", source_scope={"month": 202611, "months": [202611]},
                             row_in=len(statuses), row_out=len(statuses), row_filtered=0, row_duplicated=0)
        db.add(job); db.flush()
        records = []
        for i, status in enumerate(statuses):
            title = "验收平板 同标题" if key == "main" and i in (1, 2) else f"验收{key}商品-{i}"
            raw = RawDataRecord(file_id=upload.id, platform="jd", month=202611, country_code="CN", item_id=f"AUDIT-{key}-{i}",
                                item_name=title, item_url=f"https://item.jd.com/AUDIT-{key}-{i}.html", brand_raw="验收品牌",
                                shop_name="验收店铺", sales_qty=10 + i, sales_amount=(10+i)*100, price=100)
            db.add(raw); db.flush()
            db.add(CleanedDataRecord(clean_job_id=job.id, raw_data_id=raw.id, platform="jd", month=202611, item_id=raw.item_id,
                                    item_name=title, item_url=raw.item_url, brand_std="AUDIT", sales_qty=raw.sales_qty, calc_price=100, price=100))
            db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code=category, platform="jd"))
            model = models.get(category + "_empty", models.get(category + "_full"))
            if status == "confirmed":
                model = models[category + "_full"]
            mr = MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=model if status in ("text_only", "matched", "confirmed") else None,
                             match_status=status, matched_by="manual" if status in ("confirmed", "ignored") else "auto",
                             match_source="manual" if status in ("confirmed", "ignored") else "s1", brand_identified=1)
            db.add(mr); db.flush()
            if key == "main" and i == 6:
                from app.services.exclusion_store import upsert_exclusion_for_raw
                upsert_exclusion_for_raw(db, raw, "tablet", reason="模拟其他任务留下的旧排除")
                upsert_exclusion_for_raw(db, raw, "projector", reason="其他品类对照，不应被清理")
            if status in ("pending", "text_only"):
                db.add(MatchResultCandidate(match_result_id=mr.id, model_id=model, rank=1, score=95, match_source="s1"))
            records.append({"id": mr.id, "raw_id": raw.id, "title": title, "status": status})
        ids[key] = {"job": job.id, "rows": records}
    ids["models"] = models
    db.commit()


# Fixtures for current-category definitions, exact scope and pagination.
with SessionLocal() as db:
    db.add_all([Category(code="headphone_case", name="Case"), Category(code="many",name="Many fields"), Category(code="empty",name="No fields"), User(username="audit_headphone",name="Headphone QA",is_active=1,is_admin=0,permissions=["processing_workbench","data_management"],category_permissions=["headphone"],hashed_password=security.hash_password("LocalAudit123!"))])
    fields=["ai","ai_features","anc","bluetooth_version","bone_conduction","enc","fast_charging","gaming","health_monitoring","hifi","inear_type","ip_marking","open_back","power_type","sport","touch_screen","wearing_type"]
    for name in fields:
        db.add(MetadataSpec(category_code="headphone",spec_name=name,spec_type="text",required=int(name=="wearing_type"),spec_values="TWS,Headband" if name=="wearing_type" else "YES,NO"))
    db.add(MetadataSpec(category_code="headphone_case",spec_name="alien_case",spec_type="text",required=1))
    for i in range(205):
        db.add(MetadataSpec(category_code="many",spec_name=f"field_{i:03}",spec_type="text",required=int(i==204)))
    db.add(MetadataSpec(category_code="tablet",spec_name="anc",spec_type="text",required=0))
    db.query(RawDataRecord).filter(RawDataRecord.id == ids['xr']['rows'][0]['raw_id']).update({'item_image': '/qa-product.svg'})
    db.commit()

DIST = OUT / "dist"
PORT = int(os.environ.get("QA_PORT", "8097"))
@app.middleware("http")
async def preview_ui(request, call_next):
    if request.url.path.startswith("/api/") or request.url.path == "/health":
        return await call_next(request)
    if request.url.path == '/qa-product.svg':
        from fastapi.responses import Response
        return Response('<svg xmlns="http://www.w3.org/2000/svg" width="280" height="280"><rect width="280" height="280" fill="#eef4ff"/><text x="45" y="145" font-size="24">QA XR Glasses</text></svg>', media_type='image/svg+xml')
    candidate = (DIST / request.url.path.lstrip("/")).resolve()
    if candidate.is_relative_to(DIST.resolve()) and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(DIST / "index.html")
info={"url":f"http://127.0.0.1:{PORT}","runtime":str(RUNTIME),"ids":ids,"differences":["SQLite isolated main/analytics","PBKDF2 test accounts","no worker or live model calls"]}
(OUT / "environment.json").write_text(json.dumps(info,ensure_ascii=False,indent=2))
with SessionLocal() as db:
    for field in db.query(MetadataSpec).filter_by(category_code="tablet"):
        field.sort_order = {"屏幕尺寸": 20, "处理器": 10, "屏幕类型": 30, "anc": 40}[field.spec_name]
    for field in db.query(MetadataSpec).filter_by(category_code="headphone"):
        field.sort_order = 5 if field.spec_name == "anc" else 10
    db.commit()
import subprocess
(OUT / "data-before.json").write_bytes(subprocess.check_output([sys.executable, str(Path(__file__).with_name("db-snapshot.py"))]))
uvicorn.run(app,host="127.0.0.1",port=PORT)
