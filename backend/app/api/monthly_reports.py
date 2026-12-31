"""Personal report templates and bounded, authenticated monthly snapshot jobs."""
from datetime import datetime, timedelta
import logging
from threading import BoundedSemaphore
from uuid import uuid4

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.auth_deps import get_current_user
from app.core.permissions import PERMISSION_PRODUCT_MANAGEMENT, user_has_permission, visible_category_codes
from app.models.analytics_db import AnalyticsSession, PublishedItem, get_analytics_db
from app.models.database import SessionLocal, get_db
from app.models.monthly_reports import MonthlyRun, MonthlyTemplate
from app.models.schemas import Category, User
from app.services import monthly_reports as reports

router = APIRouter(prefix="/api/monthly-reports", tags=["monthly-reports"])
logger = logging.getLogger(__name__)
slots = BoundedSemaphore(2)
TTL = timedelta(minutes=30)


def authorized(user: User = Depends(get_current_user)):
    if not user_has_permission(user, PERMISSION_PRODUCT_MANAGEMENT):
        raise HTTPException(403, "无成品管理权限")
    return user


def category_for(db, user, code):
    category = db.query(Category).filter_by(code=code).first()
    if not category or category.code != code or not visible_category_codes(user, [code]):
        raise HTTPException(403, "无权限访问该品类")
    return category


class Save(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    design: reports.Design
    id: int | None = None
    version: int | None = None


class Generate(BaseModel):
    month: int = Field(ge=190001, le=999912)
    design: reports.Design


def templates(db, user, code):
    return db.query(MonthlyTemplate).filter_by(owner_id=user.id, category_code=code)


def serialize(row):
    return dict(id=row.id, name=row.name, version=row.version, design=row.design)


@router.get("/categories")
def categories(db: Session = Depends(get_db), user: User = Depends(authorized)):
    rows = db.query(Category).order_by(Category.sort_order, Category.name, Category.code).all()
    visible = set(visible_category_codes(user, [r.code for r in rows]))
    return [{"code": r.code, "name": r.name} for r in rows if r.code in visible]


@router.get("/{code}/options")
def options(code: str, db: Session = Depends(get_db), analytics: Session = Depends(get_analytics_db),
            user: User = Depends(authorized)):
    category = category_for(db, user, code)
    query = reports.source(db, analytics, category)
    months = query.with_entities(PublishedItem.month).distinct().order_by(PublishedItem.month.desc())
    result = {"markets": sorted(m for m, in query.with_entities(PublishedItem.country_code).distinct()),
              "fields": reports.fields(db, code), "metrics": reports.METRICS,
              "months": [m for m, in months if m and 190001 <= m <= 999912 and 1 <= m % 100 <= 12],
              "templates": [serialize(t) for t in templates(db, user, code).order_by(MonthlyTemplate.name)]}
    for k in ("platform", "brand"):
        col = reports.dimensions()[k]
        result[k + "s"] = [v for v, in query.with_entities(col).distinct().order_by(col)]
    return result


@router.post("/{code}/templates")
def save(code: str, body: Save, db: Session = Depends(get_db), user: User = Depends(authorized)):
    category_for(db, user, code)
    if not body.name.strip():
        raise HTTPException(422, "请输入模板名称")
    try:
        reports.validate(body.design, reports.fields(db, code))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    values = dict(name=body.name.strip(), design=body.design.model_dump())
    try:
        if body.id is None:
            item = MonthlyTemplate(owner_id=user.id, category_code=code, version=1, **values)
            db.add(item)
            db.flush()
        else:
            q = templates(db, user, code).filter_by(id=body.id)
            if not body.version or not q.filter_by(version=body.version).update(
                    dict(**values, version=body.version + 1), synchronize_session=False):
                raise HTTPException(409, "模板已变更或不可用，请另存为新模板或刷新后重试")
            item = q.one()
        result = serialize(item)
        db.commit()
        return result
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(409, "该品类已有同名模板，请更换名称") from exc


@router.delete("/{code}/templates/{template_id}")
def delete(code: str, template_id: int, version: int,
           db: Session = Depends(get_db), user: User = Depends(authorized)):
    category_for(db, user, code)
    if not templates(db, user, code).filter_by(id=template_id, version=version).delete():
        raise HTTPException(409, "模板已变更或不可用，请刷新后重试")
    db.commit()
    return {"deleted": True}


def calculate(run_id, body):
    try:
        with SessionLocal() as db, AnalyticsSession() as analytics:
            run = db.get(MonthlyRun, run_id)
            if not run:
                return
            user = db.get(User, run.owner_id)
            if not user or not user.is_active:
                raise HTTPException(403, "账号不可用")
            category = category_for(db, authorized(user), run.category_code)
            run.result = reports.generate(db, analytics, category, body.month, body.design)
            run.status = "done"
            db.commit()
    except Exception as exc:
        if not isinstance(exc, (ValueError, HTTPException)):
            logger.exception("Monthly report failed %s", run_id)
        error = str(exc) if isinstance(exc, ValueError) else "月报生成失败，请检查权限后重试"
        with SessionLocal() as db:
            db.query(MonthlyRun).filter_by(id=run_id).update({"status": "failed", "error": error[:300]})
            db.commit()
    finally:
        slots.release()


@router.post("/{code}/runs", status_code=202)
def start(code: str, body: Generate, tasks: BackgroundTasks, db: Session = Depends(get_db),
          user: User = Depends(authorized)):
    category_for(db, user, code)
    if not 1 <= body.month % 100 <= 12:
        raise HTTPException(422, "月份无效")
    try:
        reports.validate(body.design, reports.fields(db, code))
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not slots.acquire(blocking=False):
        raise HTTPException(429, "月报正在计算，请稍后重试")
    try:
        db.query(MonthlyRun).filter(MonthlyRun.created_at < datetime.utcnow() - TTL).delete()
        run_id = uuid4().hex
        db.add(MonthlyRun(id=run_id, owner_id=user.id, category_code=code, status="running"))
        db.commit()
        tasks.add_task(calculate, run_id, body)
        return {"id": run_id}
    except Exception:
        slots.release()
        raise


def owned_run(code: str, run_id: str, db: Session = Depends(get_db), user: User = Depends(authorized)):
    category_for(db, user, code)
    run = db.query(MonthlyRun).filter_by(id=run_id, category_code=code, owner_id=user.id).first()
    if not run or run.created_at < datetime.utcnow() - TTL:
        raise HTTPException(404, "月报不存在或已过期，请重新生成")
    return run


@router.get("/{code}/runs/{run_id}")
def status(run: MonthlyRun = Depends(owned_run)):
    return {"status": run.status, "result": run.result, "error": run.error}


@router.get("/{code}/runs/{run_id}/download")
def download(run: MonthlyRun = Depends(owned_run)):
    if run.status != "done":
        raise HTTPException(409, "请先成功生成月报")
    return Response(
        reports.workbook(run.result),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="monthly-{run.result["month"]}.xlsx"',
                 "Cache-Control": "private, no-store"},
    )
