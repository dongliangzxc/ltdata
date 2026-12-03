"""Publication replacements retain the match workbench category boundary."""
from types import SimpleNamespace

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.api import publish_api
from app.services.publisher import run_publish
from app.core.auth_deps import get_current_user
from app.models.database import get_db
from app.models.analytics_db import AnalyticsBase, PublishedItem, PublishedItemSpec, get_analytics_db
from app.models.schemas import Category, CleanJobRecord, MatchResult, PublishJob
from tests.test_publisher_batches import _seed


@pytest.mark.parametrize("empty", [False, True])
@pytest.mark.parametrize("allowed", [False, True])
def test_publish_checks_category_before_replacing_items_or_history(db, monkeypatch, empty, allowed):
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    AnalyticsBase.metadata.create_all(engine)
    analytics = sessionmaker(bind=engine)()
    monkeypatch.setattr("app.services.publisher._ensure_analytics_tables", lambda: None)
    db.add_all([Category(code="speaker", name="音箱"), Category(code="headphone", name="耳机")])
    job_id, _ = _seed(db, count=1)
    db.get(CleanJobRecord, job_id).category_code = "speaker"
    db.commit()
    run_publish(db, analytics, job_id)
    db.add(PublishJob(clean_job_id=job_id, status="done", published_count=1))
    db.commit()
    if empty:
        db.query(MatchResult).filter_by(clean_job_id=job_id).update({"match_status": "ignored"})
        db.commit()
    user = SimpleNamespace(is_admin=0, category_permissions=["speaker" if allowed else "headphone"])
    app = FastAPI()
    app.include_router(publish_api.router)
    def main_db():
        yield db
    def analytics_db():
        yield analytics
    app.dependency_overrides[get_db] = main_db
    app.dependency_overrides[get_analytics_db] = analytics_db
    app.dependency_overrides[get_current_user] = lambda: user
    history_before = db.query(PublishJob).count()
    specs_before = analytics.query(PublishedItemSpec).count()
    try:
        response = TestClient(app).post("/api/publish/run", json={"clean_job_id": job_id})
        assert response.status_code == (200 if allowed else 404), response.text
        analytics.expire_all()
        assert analytics.query(PublishedItem).count() == (0 if allowed and empty else 1)
        assert analytics.query(PublishedItemSpec).count() == (0 if allowed and empty else specs_before)
        assert db.query(PublishJob).count() == history_before + int(allowed)
        if allowed:
            assert response.json()["data"]["published_count"] == int(not empty)
    finally:
        analytics.close()
        engine.dispose()
