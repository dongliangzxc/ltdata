"""Disposable real-API acceptance server. Never opens the business database."""
import json
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent
RUNTIME = Path(tempfile.mkdtemp(prefix="luotu-model-review-"))
os.environ.update(DATABASE_URL=f"sqlite:///{RUNTIME / 'main.db'}",
                  ANALYTICS_DATABASE_URL=f"sqlite:///{RUNTIME / 'analytics.db'}",
                  UPLOAD_DIR=str(RUNTIME / "uploads"), EXPORT_DIR=str(RUNTIME / "exports"),
                  CLEAN_BACKGROUND_ENABLED="false", TRANSLATION_ENABLED="false",
                  SECRET_KEY="disposable-model-review-acceptance")
sys.path.insert(0, os.environ.get('QA_BACKEND_ROOT', str(ROOT / "backend")))
from dotenv import dotenv_values
os.environ["LLM_ENABLED"]="true"
os.environ["OPENCODE_API_KEY"]=dotenv_values(ROOT / "backend/.env").get("OPENCODE_API_KEY") or ""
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
                             platform="jd", file_ids=[upload.id], status="reviewing", source_scope={"month": 202611},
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

# Independent fixture for the existing power-bank top-40 brand filter.
with SessionLocal() as db:
    db.add(Category(code="power_bank", name="充电宝")); db.flush()
    upload = UploadFileRecord(filename="audit-powerbank.csv",platform="jd",status="done",month_range="202611",row_count=42,country_code="CN")
    db.add(upload);db.flush()
    job = CleanJobRecord(task_name="验收-powerbank",category_code="power_bank",dispatch_category_code="power_bank",platform="jd",file_ids=[upload.id],status="reviewing",source_scope={"month":202611},row_in=42,row_out=42,row_filtered=0,row_duplicated=0)
    db.add(job);db.flush()
    for i in range(42):
        code=f"PB{i:02}"
        db.add(BrandRecord(brand_code=code,brand_name=code,status="active"));db.flush()
        model=ModelRecord(category_code="power_bank",brand_code=code,model_code=f"P{i}",status="active");db.add(model);db.flush()
        raw=RawDataRecord(file_id=upload.id,platform="jd",month=202611,country_code="CN",item_id=f"PB-QA-{i}",item_name=f"充电宝验收商品{i}",item_url=f"https://item.jd.com/PB-QA-{i}.html",brand_raw=code,sales_qty=i+1,sales_amount=(i+1)*100,price=100)
        db.add(raw);db.flush()
        db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=raw.id,platform="jd",month=202611,item_id=raw.item_id,item_name=raw.item_name,item_url=raw.item_url,brand_std=code,sales_qty=raw.sales_qty,calc_price=100,price=100))
        db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code="power_bank",platform="jd"))
        mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,model_id=model.id,match_status="pending",matched_by="auto",match_source="s1",brand_identified=1);db.add(mr);db.flush()
        db.add(MatchResultCandidate(match_result_id=mr.id,model_id=model.id,rank=1,score=95,match_source="s1"))
    ids['powerbank']={'job':job.id}
    db.commit()

# Independent suggestion fixtures only.
with SessionLocal() as db:
    for n in [0, 1, 6]:
        mr=db.get(MatchResult, ids['main']['rows'][n]['id'])
        mr.model_id=ids['models']['tablet_empty'];mr.match_status='attrs_pending' if n<2 else 'model_pending'
    xr=db.get(MatchResult,ids['xr']['rows'][0]['id']);xr.model_id=ids['models']['vrar_empty'];xr.match_status='attrs_pending'
    other=db.get(MatchResult,ids['shared']['rows'][0]['id']);other.model_id=ids['models']['tablet_empty'];other.match_status='attrs_pending'
    db.add_all([MetadataSpec(category_code='tablet',spec_name='接口',spec_type='枚举型',spec_values='USB-C,HDMI,DP',required=0,single_select=0),MetadataSpec(category_code='tablet',spec_name='备注',spec_type='文本型',required=0)])
    for i,(brand,category,status,cpu) in enumerate([('AUDIT','tablet','active','骁龙8 Gen 2'),('AUDIT','tablet','active','骁龙8 Gen 3'),('OTHER','tablet','active','骁龙跨品牌'),('AUDIT','tablet','inactive','骁龙停用值'),('AUDIT','vrar','active','骁龙跨品类值')]):
        m=ModelRecord(brand_code=brand,category_code=category,model_code='SUG'+str(i),status=status)
        db.add(m);db.flush();db.add_all([ModelSpec(model_id=m.id,spec_name='处理器',spec_value=cpu),ModelSpec(model_id=m.id,spec_name='屏幕尺寸',spec_value='11.5'),ModelSpec(model_id=m.id,spec_name='屏幕类型',spec_value='IPS')])
    db.commit()


from app.models.schemas import MatchResultCandidate
with SessionLocal() as db:
    ai_model = ModelRecord(brand_code="AI_TEST", brand_name="模型验收品牌", category_code="tablet", model_code="Nova A1 8+256", model_name="Nova A1", status="active")
    wrong_model = ModelRecord(brand_code="AI_TEST", brand_name="模型验收品牌", category_code="tablet", model_code="Nova A2 8+128", model_name="Nova A2", status="active")
    ai_job = CleanJobRecord(status="reviewing", category_code="tablet", file_ids=[], task_name="模型确认隔离验收", row_in=3, row_out=3)
    db.add_all([ai_model, wrong_model, ai_job]); db.flush()
    # All required specs receive known valid sample values, independent of production metadata.
    db.query(MetadataSpec).filter_by(category_code="tablet").update({"required":0})
    ai_rows=[]
    for index,title in enumerate(["模型验收品牌 Nova A1 8+256 平板", "模型验收品牌 Nova 平板，容量及代际未知", "模型验收品牌 Nova A1 8+256 另一条平板"]):
        upload = UploadFileRecord(filename=f"AI-{index}.xlsx", platform="jd", status="done");db.add(upload);db.flush()
        raw=RawDataRecord(file_id=upload.id,platform="jd",month=202611,item_id=f"AI-VERIFY-{index}",item_name=title,brand_raw="模型验收品牌",sales_qty=7,price=100,sales_amount=700,item_url=f"https://example.invalid/ai/{index}")
        db.add(raw);db.flush()
        mr=MatchResult(clean_job_id=ai_job.id,raw_data_id=raw.id,match_status="pending",brand_identified=1);db.add(mr);db.flush()
        db.add_all([MatchResultCandidate(match_result_id=mr.id,model_id=ai_model.id,rank=1,score=95,match_source="s1"),MatchResultCandidate(match_result_id=mr.id,model_id=wrong_model.id,rank=2,score=80,match_source="s1")]);ai_rows.append(mr.id)
    db.commit()
    ids["ai"]={"job":ai_job.id,"rows":ai_rows,"model":ai_model.id,"other_model":wrong_model.id}
    pmodel=ModelRecord(brand_code="AI_TEST", brand_name="模型验收品牌", category_code="projector", model_code="Beam P9", model_name="Beam P9",status="active")
    pjob=CleanJobRecord(status="reviewing",category_code="projector",file_ids=[],task_name="模型确认缺属性验收",row_in=1,row_out=1)
    db.add_all([pmodel,pjob]);db.flush()
    db.add(MetadataSpec(category_code="projector",spec_name="AI必填属性",spec_type="文本型",required=1))
    upload=UploadFileRecord(filename="AI-incomplete.xlsx",platform="jd",status="done");db.add(upload);db.flush()
    raw=RawDataRecord(file_id=upload.id,platform="jd",month=202611,item_id="AI-INCOMPLETE",item_name="模型验收品牌 Beam P9 投影仪",brand_raw="模型验收品牌",sales_qty=3,price=200,sales_amount=600);db.add(raw);db.flush()
    mr=MatchResult(clean_job_id=pjob.id,raw_data_id=raw.id,match_status="pending",brand_identified=1);db.add(mr);db.flush()
    db.add(MatchResultCandidate(match_result_id=mr.id,model_id=pmodel.id,rank=1,score=95,match_source="s1"));db.commit()
    ids["ai_incomplete"]={"job":pjob.id,"row":mr.id,"model":pmodel.id}


# Delay only a real upstream response when explicitly armed by the race test.
from app.services import llm_service
import time
_original_ai_chat=llm_service.chat
def qa_delayed_chat(messages, **kwargs):
    response=_original_ai_chat(messages, **kwargs)
    if (OUT / "pause-ai-response").exists():
        (OUT / "response-paused").write_text("real upstream response ready")
        deadline=time.monotonic()+15
        while not (OUT / "release-ai-response").exists() and time.monotonic()<deadline:
            time.sleep(0.05)
    return response
llm_service.chat=qa_delayed_chat

from app.api import workbench_api
workbench_api._EXPORT_DIR = RUNTIME / "exports"
DIST = ROOT / "frontend/dist"
PORT = int(os.environ.get("QA_PORT", "8057"))
@app.middleware("http")
async def preview_ui(request, call_next):
    if request.url.path.startswith("/api/") or request.url.path == "/health":
        return await call_next(request)
    candidate = (DIST / request.url.path.lstrip("/")).resolve()
    if candidate.is_relative_to(DIST.resolve()) and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(DIST / "index.html")

info = {"url": f"http://127.0.0.1:{PORT}", "runtime": str(RUNTIME), "ids": ids,
        "differences": ["独立 SQLite 主库与分析库", "临时账号 pbkdf2_sha256", "后台统计预热关闭", "同步清洗，无独立 worker", "未验证生产 MySQL/压力并发"]}
(OUT / "environment.json").write_text(json.dumps(info, ensure_ascii=False, indent=2))
uvicorn.run(app, host="127.0.0.1", port=PORT)
