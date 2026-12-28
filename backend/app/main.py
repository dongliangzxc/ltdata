import logging
import re
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool
from app.core.config import settings
from app.core.permissions import is_admin_only_path, required_permission_for_path, user_has_permission
from app.core.security import verify_token, hash_password
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import Country, User
from app.api import upload, rawdata, clean, export, metadata, models_api, match_api, publish_api, auth, workbench_api, analytics_api, url_mapping_api
from app.api import rules_api, historical_api, categories_api, correction_rules_api, users_api, stats_api
from app.api import white_label_api
from app.api import monthly_reports
from app.api import model_review_api
from app.api.dispatch_api import router as dispatch_router
from app.api.upload_templates_api import router as upload_templates_router
from app.api.brands_api import router as brands_router
from app.api.countries_api import router as countries_router
from app.api.llm_api import router as llm_router
from app.api.ai_match_api import router as ai_match_router
from app.api.translation_api import router as translation_router


# 应用日志默认 INFO：清洗/匹配阶段计时、后台任务进度等诊断日志依赖此级别
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(name)s %(levelname)s %(message)s",
)


# 不需要鉴权的路径（精确匹配或前缀匹配）
_SKIP_AUTH = {"/api/auth/login", "/health"}
_SKIP_AUTH_PREFIXES = (
    "/api/workbench/download/",
    "/api/analytics/download/",
)
_UPLOAD_DOWNLOAD_PATH = re.compile(r"/api/upload/download-jobs/[0-9]+/download")


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    AnalyticsBase.metadata.create_all(bind=analytics_engine)
    # 若 users 表为空，自动创建默认管理员 admin/luotu123
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            db.add(User(username="admin", hashed_password=hash_password("luotu123"), name="管理员", is_admin=1, permissions=[]))
            db.commit()
        if db.query(Country).filter(Country.code == "CN").first() is None:
            db.add(Country(
                code="CN", name_cn="中国", name_en="China",
                currency_code="CNY", currency_symbol="¥",
                region="domestic", is_active=1, sort_order=0,
            ))
            db.commit()
    finally:
        db.close()
    # 平台统计处理进度较重，启动后后台预热并定时刷新，避免首个请求等待
    stats_api.start_progress_background_refresher()
    yield


app = FastAPI(title="洛图数据处理平台", version="0.1.0", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def _authorize_request(path: str, token: str):
    """Keep the complete synchronous database session in one worker thread."""
    username = verify_token(token) if token else None
    if not username:
        return JSONResponse(status_code=401, content={"code": 401, "message": "未登录或登录已过期"})

    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == username).first()
        if not user or user.is_active != 1:
            return JSONResponse(status_code=401, content={"code": 401, "message": "用户不存在或已停用"})
        if is_admin_only_path(path) and user.is_admin != 1:
            return JSONResponse(status_code=403, content={"code": 403, "message": "无权限访问该功能"})
        permission_key = required_permission_for_path(path)
        if permission_key and not user_has_permission(user, permission_key):
            return JSONResponse(status_code=403, content={"code": 403, "message": "无权限访问该功能"})
    finally:
        db.close()


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    path = request.url.path
    # Only the file link uses its own secret token; job metadata requires login.
    upload_download = request.method == "GET" and _UPLOAD_DOWNLOAD_PATH.fullmatch(path)
    if path in _SKIP_AUTH or path.startswith(_SKIP_AUTH_PREFIXES) or upload_download:
        return await call_next(request)
    token = request.headers.get("Authorization", "").removeprefix("Bearer ").strip()
    rejection = await run_in_threadpool(_authorize_request, path, token)
    if rejection is not None:
        return rejection
    return await call_next(request)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"code": 500, "message": str(exc), "data": None},
    )


app.include_router(auth.router)
app.include_router(upload.router)
app.include_router(rawdata.router)
app.include_router(clean.router)
app.include_router(export.router)
app.include_router(metadata.router)
app.include_router(models_api.router)
app.include_router(match_api.router)
app.include_router(model_review_api.router)
app.include_router(publish_api.router)
app.include_router(workbench_api.router)
app.include_router(analytics_api.router)
app.include_router(monthly_reports.router)
app.include_router(url_mapping_api.router)
app.include_router(rules_api.router)
app.include_router(historical_api.router)
app.include_router(categories_api.router)
app.include_router(correction_rules_api.router)
app.include_router(users_api.router)
app.include_router(stats_api.router)
app.include_router(white_label_api.router)
app.include_router(dispatch_router)
app.include_router(upload_templates_router)
app.include_router(brands_router)
app.include_router(countries_router)
app.include_router(translation_router)
app.include_router(llm_router)
app.include_router(ai_match_router)


@app.get("/health")
def health():
    return {"status": "ok"}
