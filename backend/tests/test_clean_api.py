from datetime import datetime

import pytest
from sqlalchemy import event

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.clean import router, _acquire_clean_scope_lock, _release_clean_scope_lock, _clean_scope_lock_key
from app.core.auth_deps import get_current_user
from app.services.clean_task_snapshot import get_monthly_clean_pool, upsert_monthly_task_snapshot
from app.models.database import get_db
from app.models.schemas import (
    Category,
    CleanJobItemRecord,
    CleanJobRecord,
    CleanedDataRecord,
    BrandRecord,
    DispatchBatch,
    DispatchItem,
    FilteredItem,
    InterventionRule,
    ItemUrlMapping,
    MatchResult,
    MatchResultAttr,
    MatchResultCandidate,
    ModelRecord,
    PublishJob,
    RawDataRecord,
    UploadFileRecord,
)


class DummyUser:
    def __init__(self, *, is_admin=0, category_permissions=None):
        self.is_admin = is_admin
        self.category_permissions = category_permissions


@pytest.fixture(autouse=True)
def synchronous_cleaning_compatibility(monkeypatch):
    """Keep this module's synchronous rollback tests; async coverage is separate."""
    monkeypatch.setattr("app.core.config.settings.CLEAN_BACKGROUND_ENABLED", False)


def _make_client(db, *, current_user=None, raise_server_exceptions=True):
    app = FastAPI()
    app.include_router(router)

    def override_db():
        yield db

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_current_user] = lambda: current_user or DummyUser(is_admin=1)
    return TestClient(app, raise_server_exceptions=raise_server_exceptions)


def _create_monthly_pending_row(db, item_id="sb-1", month=202605):
    category = db.query(Category).filter_by(code="soundbar").first()
    if not category:
        category = Category(code="soundbar", name="回音壁")
        db.add(category)
        db.flush()
    upload = UploadFileRecord(filename=f"{item_id}.xlsx", platform="jd", row_count=1, status="done")
    db.add(upload)
    db.flush()
    raw = RawDataRecord(file_id=upload.id, platform="jd", month=month, item_id=item_id, item_name=f"商品{item_id}")
    db.add(raw)
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="soundbar"))
    db.commit()
    return raw, batch, upload


def test_run_dispatch_batch_clean_creates_one_job_per_category(db):
    client = _make_client(db)
    file_record = UploadFileRecord(filename="dispatch-clean.xlsx", platform="jd", row_count=2, status="done")
    db.add(file_record)
    db.flush()
    first_raw = RawDataRecord(
        file_id=file_record.id,
        platform="jd",
        month=202605,
        item_id="laser-tv-1",
        item_name="海信激光电视",
        brand_raw="海信",
        sales_qty=10,
        sales_amount=1000,
    )
    second_raw = RawDataRecord(
        file_id=file_record.id,
        platform="jd",
        month=202605,
        item_id="tv-1",
        item_name="普通电视",
        brand_raw="TCL",
        sales_qty=5,
        sales_amount=500,
    )
    db.add_all([first_raw, second_raw])
    db.flush()
    batch = DispatchBatch(file_id=file_record.id, status="done", total_rows=2, dispatched_rows=3, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=first_raw.id, category_code="projector", matched_rule_id=1),
        DispatchItem(batch_id=batch.id, raw_data_id=first_raw.id, category_code="tv", matched_rule_id=2),
        DispatchItem(batch_id=batch.id, raw_data_id=second_raw.id, category_code="tv", matched_rule_id=3),
    ])
    db.commit()

    response = client.post(f"/api/clean/run-dispatch-batch", json={"dispatch_batch_id": batch.id, "rules": {"dedup": True}})

    assert response.status_code == 200
    payload = response.json()
    assert payload["dispatch_batch_id"] == batch.id
    assert [job["dispatch_category_code"] for job in payload["jobs"]] == ["projector", "tv"]
    jobs = db.query(CleanJobRecord).order_by(CleanJobRecord.dispatch_category_code).all()
    assert [(job.dispatch_category_code, job.row_in, job.row_out) for job in jobs] == [
        ("projector", 1, 1),
        ("tv", 2, 2),
    ]
    assert db.query(CleanedDataRecord).count() == 3


def test_list_clean_jobs_returns_beijing_time_and_scope_description(db):
    client = _make_client(db)
    category = Category(code="projector", name="投影仪")
    file_record = UploadFileRecord(
        filename="jd-projector-202605.xlsx",
        platform="jd",
        month_range="202605",
        row_count=10,
        status="done",
    )
    db.add_all([category, file_record])
    db.flush()
    batch = DispatchBatch(file_id=file_record.id, status="done", total_rows=10, dispatched_rows=8, unmatched_rows=2)
    db.add(batch)
    db.flush()
    job = CleanJobRecord(
        file_ids=[file_record.id],
        rules={"dedup": True},
        status="done",
        row_in=8,
        row_out=7,
        dispatch_batch_id=batch.id,
        dispatch_category_code="projector",
        created_at=datetime(2026, 5, 27, 1, 2, 3),
    )
    db.add(job)
    db.commit()

    response = client.get("/api/clean/jobs")

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["created_at"] == "2026-05-27 09:02:03"
    assert payload[0]["scope_desc"] == (
        f"分发批次#{batch.id} / 品类：投影仪（projector） / 平台：jd / "
        "月份：202605 / 文件：jd-projector-202605.xlsx"
    )


def test_list_clean_jobs_sorts_by_updated_at(db):
    client = _make_client(db)
    category = Category(code="projector", name="投影仪")
    db.add(category)
    db.flush()
    first = CleanJobRecord(
        file_ids=[], rules={"dedup": True}, status="reviewing",
        category_code="projector", platform="jd",
        created_at=datetime(2026, 5, 1), updated_at=datetime(2026, 5, 2),
    )
    second = CleanJobRecord(
        file_ids=[], rules={"dedup": True}, status="reviewing",
        category_code="projector", platform="jd",
        created_at=datetime(2026, 5, 3), updated_at=datetime(2026, 5, 1),
    )
    db.add_all([first, second])
    db.commit()

    response = client.get("/api/clean/jobs?sort_by=updated_at&order=desc")
    assert response.status_code == 200
    ids = [item["id"] for item in response.json()]
    assert ids == [first.id, second.id]
    assert response.json()[0]["updated_at"] == "2026-05-02 08:00:00"

    response = client.get("/api/clean/jobs?sort_by=created_at&order=desc")
    ids = [item["id"] for item in response.json()]
    assert ids == [second.id, first.id]


def test_list_clean_jobs_uses_legacy_scope_when_category_code_without_snapshot_markers(db):
    client = _make_client(db)
    category = Category(code="router", name="路由器")
    file_record = UploadFileRecord(
        filename="jd-router-202605.xlsx",
        platform="jd",
        month_range="202605",
        row_count=5,
        status="done",
    )
    db.add_all([category, file_record])
    db.flush()
    batch = DispatchBatch(file_id=file_record.id, status="done", total_rows=5, dispatched_rows=5, unmatched_rows=0)
    db.add(batch)
    db.flush()
    job = CleanJobRecord(
        file_ids=[file_record.id],
        rules={"dedup": True},
        status="done",
        row_in=5,
        row_out=5,
        dispatch_batch_id=batch.id,
        dispatch_category_code="router",
        category_code="router",
        created_at=datetime(2026, 5, 27, 1, 2, 3),
    )
    db.add(job)
    db.commit()

    response = client.get("/api/clean/jobs")

    assert response.status_code == 200
    payload = response.json()
    assert payload[0]["scope_desc"] == (
        f"分发批次#{batch.id} / 品类：路由器（router） / 平台：jd / "
        "月份：202605 / 文件：jd-router-202605.xlsx"
    )


def test_list_clean_jobs_batches_category_lookup_for_same_category(db):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    db.add(category)
    db.flush()
    db.add_all([
        CleanJobRecord(
            file_ids=[],
            rules={"dedup": True},
            status="done",
            task_name=f"回音壁 / jd / {index}",
            category_code="soundbar",
            platform="jd",
            source_scope={"months": [202605]},
        )
        for index in range(3)
    ])
    db.commit()

    category_selects = 0

    def count_category_selects(conn, cursor, statement, parameters, context, executemany):
        nonlocal category_selects
        normalized = " ".join(statement.lower().split())
        if normalized.startswith("select") and " from categories " in normalized:
            category_selects += 1

    event.listen(db.bind, "before_cursor_execute", count_category_selects)
    try:
        response = client.get("/api/clean/jobs")
    finally:
        event.remove(db.bind, "before_cursor_execute", count_category_selects)

    assert response.status_code == 200
    assert len(response.json()) == 3
    assert category_selects == 1


def test_list_clean_jobs_applies_limit_before_serializing_jobs(db):
    client = _make_client(db)
    db.add_all([
        CleanJobRecord(
            file_ids=[],
            rules={"dedup": True},
            status="done",
            task_name=f"任务{index}",
            category_code="soundbar",
            platform="jd",
            source_scope={"months": [202605]},
            created_at=datetime(2026, 1, index + 1),
        )
        for index in range(3)
    ])
    db.commit()

    response = client.get("/api/clean/jobs", params={"limit": 2})

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert [item["task_name"] for item in payload] == ["任务2", "任务1"]


def test_list_clean_jobs_returns_match_summary_counts(db):
    client = _make_client(db)
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="reviewing",
        row_in=6,
        row_out=6,
        task_name="路由器 第1批",
        category_code="router",
    )
    db.add(job)
    db.flush()
    db.add_all([
        MatchResult(clean_job_id=job.id, raw_data_id=1, match_status="url_matched"),
        MatchResult(clean_job_id=job.id, raw_data_id=2, match_status="matched"),
        MatchResult(clean_job_id=job.id, raw_data_id=3, match_status="confirmed"),
        MatchResult(clean_job_id=job.id, raw_data_id=4, match_status="pending"),
        MatchResult(clean_job_id=job.id, raw_data_id=5, match_status="text_only"),
        MatchResult(clean_job_id=job.id, raw_data_id=6, match_status="disputed"),
    ])
    db.commit()

    response = client.get("/api/clean/jobs")

    assert response.status_code == 200
    payload = response.json()[0]
    assert payload["confirmed_count"] == 1
    assert payload["publishable_count"] == 3
    assert payload["pending_count"] == 2
    assert payload["disputed_count"] == 1


def test_list_clean_jobs_includes_month_for_monthly_task(db):
    client = _make_client(db)
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="reviewing",
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
    )
    db.add(job)
    db.commit()

    response = client.get("/api/clean/jobs")

    assert response.status_code == 200
    jobs_by_id = {item["id"]: item for item in response.json()}
    assert jobs_by_id[job.id]["month"] == 202605


@pytest.mark.parametrize("source_scope", [
    {"months": [202605, 202606]},
    {"months": ["bad"]},
    {"months": None},
])
def test_list_clean_jobs_returns_no_month_for_malformed_source_scope(db, source_scope):
    client = _make_client(db)
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="reviewing",
        task_name="回音壁 / jd / malformed",
        category_code="soundbar",
        platform="jd",
        source_scope=source_scope,
    )
    db.add(job)
    db.commit()

    response = client.get("/api/clean/jobs")

    assert response.status_code == 200
    jobs_by_id = {item["id"]: item for item in response.json()}
    assert jobs_by_id[job.id]["month"] is None


def test_list_clean_jobs_filters_active_and_archived_views(db):
    client = _make_client(db)
    active_job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        task_name="活跃任务",
        category_code="camera",
        platform="jd",
        source_scope={"months": [202605]},
    )
    archived_job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="archived",
        task_name="已删除任务",
        category_code="camera",
        platform="jd",
        source_scope={"months": [202605]},
    )
    db.add_all([active_job, archived_job])
    db.commit()

    active_response = client.get("/api/clean/jobs")
    assert active_response.status_code == 200
    assert [item["id"] for item in active_response.json()] == [active_job.id]

    archived_response = client.get("/api/clean/jobs", params={"view": "archived"})
    assert archived_response.status_code == 200
    archived_payload = archived_response.json()
    assert [item["id"] for item in archived_payload] == [archived_job.id]
    assert archived_payload[0]["status"] == "archived"

    all_response = client.get("/api/clean/jobs", params={"view": "all"})
    assert all_response.status_code == 200
    assert {item["id"] for item in all_response.json()} == {active_job.id, archived_job.id}


def test_delete_clean_job_archives_task_and_hides_from_default_list(db):
    client = _make_client(db)
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        task_name="待删除任务",
        category_code="camera",
        platform="jd",
        source_scope={"months": [202605]},
    )
    db.add(job)
    db.commit()

    response = client.delete(f"/api/clean/jobs/{job.id}")

    assert response.status_code == 200
    assert response.json()["status"] == "archived"
    db.refresh(job)
    assert job.status == "archived"

    active_response = client.get("/api/clean/jobs")
    assert [item["id"] for item in active_response.json()] == []

    archived_response = client.get("/api/clean/jobs", params={"view": "archived"})
    assert [item["id"] for item in archived_response.json()] == [job.id]


def test_get_clean_pool_summary_endpoint_returns_pending_counts(db):
    client = _make_client(db)
    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename="router-pool.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([category, upload])
    db.flush()

    raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    db.add(raw)
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="router"))
    db.commit()

    response = client.get(f"/api/clean/pool/summary?dispatch_batch_id={batch.id}")

    assert response.status_code == 200
    assert response.json() == [{
        "category_code": "router",
        "category_name": "路由器",
        "platform": "jd",
        "current_batch_count": 1,
        "pending_count": 1,
        "active_job_count": 0,
    }]


def test_get_monthly_clean_pool_uses_category_scoped_query_when_limited(db):
    categories = [
        Category(code="action_cameras", name="运动相机"),
        Category(code="router", name="路由器"),
    ]
    upload = UploadFileRecord(filename="monthly-scoped-limit.xlsx", platform="jd", row_count=4, status="done")
    db.add_all([*categories, upload])
    db.flush()

    rows = [
        RawDataRecord(file_id=upload.id, platform="jd", month=202601, item_id="cam-1", item_name="相机1"),
        RawDataRecord(file_id=upload.id, platform="jd", month=202602, item_id="cam-2", item_name="相机2"),
        RawDataRecord(file_id=upload.id, platform="jd", month=202601, item_id="router-1", item_name="路由1"),
        RawDataRecord(file_id=upload.id, platform="jd", month=202602, item_id="router-2", item_name="路由2"),
    ]
    db.add_all(rows)
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=4, dispatched_rows=4, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=rows[0].id, category_code="action_cameras"),
        DispatchItem(batch_id=batch.id, raw_data_id=rows[1].id, category_code="action_cameras"),
        DispatchItem(batch_id=batch.id, raw_data_id=rows[2].id, category_code="router"),
        DispatchItem(batch_id=batch.id, raw_data_id=rows[3].id, category_code="router"),
    ])
    db.commit()

    grouped_dispatch_queries = []

    def collect_grouped_queries(conn, cursor, statement, parameters, context, executemany):
        normalized = " ".join(statement.lower().split())
        if " from dispatch_items " in normalized and " group by " in normalized:
            grouped_dispatch_queries.append(normalized)

    event.listen(db.bind, "before_cursor_execute", collect_grouped_queries)
    try:
        result = get_monthly_clean_pool(db, limit=1)
    finally:
        event.remove(db.bind, "before_cursor_execute", collect_grouped_queries)

    assert [row["category_code"] for row in result] == ["action_cameras"]
    assert len(grouped_dispatch_queries) == 1
    assert "dispatch_items.category_code =" in grouped_dispatch_queries[0]



def test_get_monthly_clean_pool_applies_limit_before_returning_all_groups(db):
    client = _make_client(db)
    categories = [Category(code=f"cat{index}", name=f"品类{index}") for index in range(3)]
    upload = UploadFileRecord(filename="monthly-limit.xlsx", platform="jd", row_count=3, status="done")
    db.add_all([*categories, upload])
    db.flush()

    rows = [
        RawDataRecord(
            file_id=upload.id,
            platform="jd",
            month=202605 + index,
            item_id=f"item-{index}",
            item_name=f"商品{index}",
        )
        for index in range(3)
    ]
    db.add_all(rows)
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=3, dispatched_rows=3, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=row.id, category_code=category.code)
        for row, category in zip(rows, categories)
    ])
    db.commit()

    response = client.get("/api/clean/pool/monthly", params={"limit": 2})

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 2
    assert [item["category_code"] for item in payload] == ["cat0", "cat1"]


def test_get_monthly_clean_pool_groups_pending_by_category_platform_month(db):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-pool.xlsx", platform="jd", row_count=3, status="done")
    db.add_all([category, upload])
    db.flush()

    first = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    second = RawDataRecord(file_id=upload.id, platform="京东", month=202605, item_id="sb-2", item_name="三星回音壁")
    third = RawDataRecord(file_id=upload.id, platform="jd", month=202606, item_id="sb-3", item_name="BOSE回音壁")
    db.add_all([first, second, third])
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=3, dispatched_rows=3, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=first.id, category_code="soundbar"),
        DispatchItem(batch_id=batch.id, raw_data_id=second.id, category_code="soundbar"),
        DispatchItem(batch_id=batch.id, raw_data_id=third.id, category_code="soundbar"),
    ])
    db.commit()

    response = client.get("/api/clean/pool/monthly")

    assert response.status_code == 200
    assert response.json() == [
        {
            "category_code": "soundbar",
            "category_name": "回音壁",
            "platform": "jd",
            "month": 202605,
            "dispatched_count": 2,
            "pending_count": 2,
            "queued_count": 0,
            "existing_job_id": None,
            "existing_job_name": None,
            "existing_job_status": None,
            "has_reviewed_or_published": False,
        },
        {
            "category_code": "soundbar",
            "category_name": "回音壁",
            "platform": "jd",
            "month": 202606,
            "dispatched_count": 1,
            "pending_count": 1,
            "queued_count": 0,
            "existing_job_id": None,
            "existing_job_name": None,
            "existing_job_status": None,
            "has_reviewed_or_published": False,
        },
    ]


def test_get_monthly_clean_pool_excludes_existing_snapshot_items_from_pending_count(db):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-pending-exclusion.xlsx", platform="jd", row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    first = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    second = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-2", item_name="三星回音壁")
    db.add_all([first, second])
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=first.id, category_code="soundbar"),
        DispatchItem(batch_id=batch.id, raw_data_id=second.id, category_code="soundbar"),
    ])
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="reviewing",
        task_name="回音壁 / 京东 / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(
        clean_job_id=job.id,
        raw_data_id=first.id,
        category_code="soundbar",
        platform="jd",
        dispatch_batch_id=batch.id,
    ))
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    assert response.json()[0]["pending_count"] == 1


def test_get_monthly_clean_pool_uses_latest_done_batch_per_file(db):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-latest.xlsx", platform="jd", row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    first = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    second = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-2", item_name="三星回音壁")
    db.add_all([first, second])
    db.flush()

    old_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    new_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=1, unmatched_rows=1)
    db.add_all([old_batch, new_batch])
    db.flush()
    db.add_all([
        DispatchItem(batch_id=old_batch.id, raw_data_id=first.id, category_code="soundbar"),
        DispatchItem(batch_id=old_batch.id, raw_data_id=second.id, category_code="soundbar"),
        DispatchItem(batch_id=new_batch.id, raw_data_id=second.id, category_code="soundbar"),
    ])
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    row = response.json()[0]
    assert row["dispatched_count"] == 1
    assert row["pending_count"] == 1


def test_upsert_monthly_force_reclean_drops_stale_snapshot_rows(db):
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-reclean-latest.xlsx", platform="jd", row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    first = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    second = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-2", item_name="三星回音壁")
    db.add_all([first, second])
    db.flush()

    old_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    new_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=1, unmatched_rows=1)
    db.add_all([old_batch, new_batch])
    db.flush()
    db.add_all([
        DispatchItem(batch_id=old_batch.id, raw_data_id=first.id, category_code="soundbar"),
        DispatchItem(batch_id=old_batch.id, raw_data_id=second.id, category_code="soundbar"),
        DispatchItem(batch_id=new_batch.id, raw_data_id=second.id, category_code="soundbar"),
    ])

    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=2,
        row_out=2,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [old_batch.id], "file_ids": [upload.id]},
    )
    db.add(job)
    db.flush()
    db.add_all([
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first.id, category_code="soundbar", platform="jd", dispatch_batch_id=old_batch.id),
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=second.id, category_code="soundbar", platform="jd", dispatch_batch_id=old_batch.id),
    ])
    db.commit()

    job, snapshot_count, action, _ = upsert_monthly_task_snapshot(
        db,
        category_code="soundbar",
        platform="jd",
        month=202605,
        rules={"dedup": True},
        force_reclean=True,
    )

    items = db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).all()
    assert snapshot_count == 1
    assert action == "appended"
    assert [item.raw_data_id for item in items] == [second.id]
    assert job.row_in == 1


def test_get_monthly_clean_pool_exposes_active_monthly_job_for_append_or_reclean(db):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-existing.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([category, upload])
    db.flush()

    raw = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    db.add(raw)
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="soundbar"))
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="reviewing",
        task_name="回音壁 / 京东 / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
    )
    db.add(job)
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    assert response.json() == [{
        "category_code": "soundbar",
        "category_name": "回音壁",
        "platform": "jd",
        "month": 202605,
        "dispatched_count": 1,
        "pending_count": 1,
        "queued_count": 0,
        "existing_job_id": job.id,
        "existing_job_name": "回音壁 / 京东 / 202605",
        "existing_job_status": "reviewing",
        "has_reviewed_or_published": False,
    }]


def test_get_monthly_clean_pool_shows_scope_with_archived_monthly_job(db):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-existing-alias.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([category, upload])
    db.flush()

    raw = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    db.add(raw)
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="soundbar"))
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="archived",
        task_name="回音壁 / 京东 / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(
        clean_job_id=job.id,
        raw_data_id=raw.id,
        category_code="soundbar",
        platform="jd",
        dispatch_batch_id=batch.id,
    ))
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    assert response.json() == [
        {
            "category_code": "soundbar",
            "category_name": "回音壁",
            "platform": "jd",
            "month": 202605,
            "dispatched_count": 1,
            "pending_count": 0,
            "queued_count": 1,
            "existing_job_id": None,
            "existing_job_name": None,
            "existing_job_status": None,
            "has_reviewed_or_published": False,
        }
    ]


def test_monthly_pool_filter_supports_publish_warning_scope(db):
    client = _make_client(db)
    _create_monthly_pending_row(db, item_id="sb-1", month=202605)
    _create_monthly_pending_row(db, item_id="sb-2", month=202606)

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["month"] == 202605
    assert response.json()[0]["pending_count"] == 1


def test_monthly_pool_ignores_existing_job_with_malformed_month_scope(db):
    client = _make_client(db)
    _create_monthly_pending_row(db, item_id="sb-1", month=202605)
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="reviewing",
        task_name="回音壁 / jd / malformed",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": ["bad"], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
    )
    db.add(job)
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["pending_count"] == 1
    assert response.json()[0]["existing_job_id"] is None


def test_upsert_monthly_clean_task_creates_new_monthly_task(db, monkeypatch):
    client = _make_client(db)
    _create_monthly_pending_row(db, item_id="sb-1")
    snapshot_calls = []

    def fake_upsert_monthly_task_snapshot(db_session, **kwargs):
        snapshot_calls.append(kwargs)
        job = CleanJobRecord(
            file_ids=[],
            rules={"dedup": True},
            status="reviewing",
            row_in=1,
            row_out=1,
            task_name="回音壁 / jd / 202605",
            category_code="soundbar",
            platform="jd",
            source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
        )
        db_session.add(job)
        db_session.flush()
        return job, 1, "created", []

    monkeypatch.setattr("app.api.clean._run_clean_and_match_for_job", lambda *args, **kwargs: None)
    monkeypatch.setattr("app.api.clean.upsert_monthly_task_snapshot", fake_upsert_monthly_task_snapshot)

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
        "force_reclean": True,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["action"] == "created"
    assert payload["snapshot_count"] == 1
    assert payload["match_status"] == "done"
    assert payload["job"]["task_name"] == "回音壁 / jd / 202605"
    assert payload["job"]["category_code"] == "soundbar"
    assert payload["job"]["platform"] == "jd"
    assert payload["job"]["source_scope"]["months"] == [202605]
    assert snapshot_calls and snapshot_calls[0]["force_reclean"] is True


def test_upsert_monthly_clean_task_appends_with_malformed_existing_scope_lists(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": "jd", "dispatch_batch_ids": None, "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.commit()

    _, second_batch, second_upload = _create_monthly_pending_row(db, item_id="sb-2")

    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 2, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["action"] == "appended"
    assert payload["job"]["id"] == job.id
    assert payload["job"]["source_scope"]["months"] == [202605]
    assert payload["job"]["source_scope"]["platforms"] == ["jd"]
    assert payload["job"]["source_scope"]["dispatch_batch_ids"] == [second_batch.id]
    assert set(payload["job"]["source_scope"]["file_ids"]) == {first_upload.id, second_upload.id}



def test_upsert_monthly_clean_task_appends_skips_malformed_existing_scope_values(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=["bad"],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={
            "months": [202605, "bad"],
            "platforms": ["jd"],
            "dispatch_batch_ids": ["bad"],
            "file_ids": ["bad"],
        },
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.commit()

    _, second_batch, second_upload = _create_monthly_pending_row(db, item_id="sb-2")

    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 2)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 2, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["action"] == "appended"
    assert payload["job"]["source_scope"]["months"] == [202605]
    assert payload["job"]["source_scope"]["dispatch_batch_ids"] == [second_batch.id]
    assert payload["job"]["source_scope"]["file_ids"] == [second_upload.id]
    assert payload["job"]["file_ids"] == [second_upload.id]



def test_upsert_monthly_clean_task_restores_archived_monthly_task(db, monkeypatch):
    client = _make_client(db)
    raw, batch, upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="archived",
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [batch.id], "file_ids": [upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(
        clean_job_id=job.id,
        raw_data_id=raw.id,
        category_code="soundbar",
        platform="jd",
        dispatch_batch_id=batch.id,
    ))
    db.commit()

    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 1)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 1, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
        "force_reclean": True,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["action"] == "appended"
    assert payload["job"]["id"] == job.id
    assert payload["job"]["status"] == "reviewing"
    assert payload["snapshot_count"] == 1


def test_upsert_monthly_clean_task_appends_to_existing_task_and_reruns(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.commit()

    _, second_batch, second_upload = _create_monthly_pending_row(db, item_id="sb-2")
    run_match_calls = []

    def fake_run_match(match_db, clean_job_id, **kwargs):
        run_match_calls.append(clean_job_id)
        return {"total": 2, "matched": 0}

    monkeypatch.setattr("app.api.clean.run_match", fake_run_match)

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["action"] == "appended"
    assert payload["snapshot_count"] == 1
    assert payload["job"]["id"] == job.id
    assert payload["job"]["status"] == "reviewing"
    assert set(payload["job"]["source_scope"]["dispatch_batch_ids"]) == {first_batch.id, second_batch.id}
    assert set(payload["job"]["source_scope"]["file_ids"]) == {first_upload.id, second_upload.id}
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 2
    assert db.query(CleanedDataRecord).filter_by(clean_job_id=job.id).count() == 2
    assert run_match_calls == [job.id]


@pytest.mark.parametrize(
    ("match_status", "extra_fields"),
    [
        ("confirmed", {"model_id": 1, "matched_by": "manual", "review_note": "已确认"}),
        ("excluded", {"disable_reason": "不属于分析范围", "is_disabled": 1}),
        ("disputed", {"dispute_reason": "型号不确定"}),
    ],
)
def test_upsert_monthly_clean_task_rejects_existing_review_state(db, match_status, extra_fields):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=first_raw.id, match_status=match_status, **extra_fields))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 400
    assert "已有人工处理或发布记录" in response.json()["detail"]
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 1


@pytest.mark.parametrize(
    "extra_fields",
    [
        {"is_disabled": 1},
        {"sales_coefficient": 0.8},
        {"dispute_reason": "原因待复核"},
        {"review_note": "人工备注"},
        {"reviewed_at": datetime.utcnow()},
    ],
)
def test_upsert_monthly_clean_task_rejects_existing_review_markers(db, extra_fields):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=first_raw.id, match_status="matched", **extra_fields))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 400
    assert "已有人工处理或发布记录" in response.json()["detail"]
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 1


def test_upsert_monthly_clean_task_rejects_existing_attrs(db):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    match_result = MatchResult(clean_job_id=job.id, raw_data_id=first_raw.id, match_status="matched")
    db.add(match_result)
    db.flush()
    db.add(MatchResultAttr(match_result_id=match_result.id, attr_name="尺寸", attr_value="65寸", rule_id=None))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 400
    assert "已有人工处理或发布记录" in response.json()["detail"]
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 1


def test_upsert_monthly_clean_task_rejects_existing_publish_history(db):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.add(PublishJob(clean_job_id=job.id, status="done", published_count=1))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 400
    assert "已有人工处理或发布记录" in response.json()["detail"]
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 1


def test_upsert_monthly_clean_task_force_rebuild_clears_downstream_and_rebuilds(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="archived",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    match_result = MatchResult(clean_job_id=job.id, raw_data_id=first_raw.id, match_status="confirmed", review_note="已确认")
    db.add(match_result)
    db.flush()
    match_result_id = match_result.id
    db.add(MatchResultAttr(match_result_id=match_result_id, attr_name="尺寸", attr_value="65寸", rule_id=None))
    db.add(MatchResultCandidate(match_result_id=match_result_id, model_id=1, score=100, rank=1, match_source="test"))
    db.add(CleanedDataRecord(clean_job_id=job.id, raw_data_id=first_raw.id))
    db.add(FilteredItem(clean_job_id=job.id, raw_data_id=first_raw.id))
    db.add(PublishJob(clean_job_id=job.id, status="done", published_count=1))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    deleted_analytics = []
    monkeypatch.setattr("app.api.clean.delete_published_data", lambda analytics_db, clean_job_id: deleted_analytics.append(clean_job_id))
    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 1)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 1, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
        "force_rebuild": True,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["job"]["id"] == job.id
    assert payload["job"]["status"] == "reviewing"
    assert db.query(PublishJob).filter_by(clean_job_id=job.id).count() == 0
    assert db.query(MatchResult).filter_by(clean_job_id=job.id).count() == 0
    assert db.query(MatchResultAttr).filter_by(match_result_id=match_result_id).count() == 0
    assert db.query(MatchResultCandidate).filter_by(match_result_id=match_result_id).count() == 0
    assert db.query(CleanedDataRecord).filter_by(clean_job_id=job.id).count() == 0
    assert db.query(FilteredItem).filter_by(clean_job_id=job.id).count() == 0
    assert deleted_analytics == [job.id]


def test_upsert_monthly_clean_task_force_rebuild_recaptures_old_snapshot_rows(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    second_raw, second_batch, second_upload = _create_monthly_pending_row(db, item_id="sb-2")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="archived",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=first_raw.id, match_status="confirmed", review_note="已确认"))
    db.commit()

    monkeypatch.setattr("app.api.clean.delete_published_data", lambda analytics_db, clean_job_id: None)
    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 2)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 2, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
        "force_rebuild": True,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["snapshot_count"] == 2
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 2
    item_raw_ids = {row.raw_data_id for row in db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).all()}
    assert item_raw_ids == {first_raw.id, second_raw.id}


def test_upsert_monthly_force_reclean_uses_latest_dispatch_and_drops_stale_rows(db, monkeypatch):
    client = _make_client(db)
    category = Category(code="soundbar", name="回音壁")
    upload = UploadFileRecord(filename="monthly-reclean-api.xlsx", platform="jd", row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    first = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼回音壁")
    second = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-2", item_name="三星回音壁")
    db.add_all([first, second])
    db.flush()

    old_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    new_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=1, unmatched_rows=1)
    db.add_all([old_batch, new_batch])
    db.flush()
    db.add_all([
        DispatchItem(batch_id=old_batch.id, raw_data_id=first.id, category_code="soundbar"),
        DispatchItem(batch_id=old_batch.id, raw_data_id=second.id, category_code="soundbar"),
        DispatchItem(batch_id=new_batch.id, raw_data_id=second.id, category_code="soundbar"),
    ])

    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=2,
        row_out=2,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [old_batch.id], "file_ids": [upload.id]},
    )
    db.add(job)
    db.flush()
    db.add_all([
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first.id, category_code="soundbar", platform="jd", dispatch_batch_id=old_batch.id),
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=second.id, category_code="soundbar", platform="jd", dispatch_batch_id=old_batch.id),
    ])
    db.commit()

    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 1)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 1, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
        "force_reclean": True,
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["job"]["id"] == job.id
    assert payload["snapshot_count"] == 1
    items = db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).all()
    assert [item.raw_data_id for item in items] == [second.id]
    assert payload["job"]["row_in"] == 1


def test_monthly_pool_exposes_archived_job_with_downstream_for_rebuild(db):
    client = _make_client(db)
    raw, batch, upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="archived",
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [batch.id], "file_ids": [upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=batch.id))
    db.add(PublishJob(clean_job_id=job.id, status="done", published_count=1))
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["existing_job_id"] == job.id
    assert items[0]["existing_job_status"] == "archived"
    assert items[0]["has_reviewed_or_published"] is True


def test_monthly_pool_skips_archived_job_without_downstream(db):
    client = _make_client(db)
    raw, batch, upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="archived",
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [batch.id], "file_ids": [upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=batch.id))
    db.commit()

    response = client.get("/api/clean/pool/monthly?category_code=soundbar&platform=jd&month=202605")

    assert response.status_code == 200
    items = response.json()
    assert len(items) == 1
    assert items[0]["existing_job_id"] is None
    assert items[0]["existing_job_status"] is None
    assert items[0]["has_reviewed_or_published"] is False


@pytest.mark.parametrize("status", ["queued", "cleaning", "matching", "processing"])
def test_upsert_monthly_clean_task_rejects_processing_existing_task(db, status):
    client = _make_client(db)
    _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status=status,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [], "file_ids": []},
    )
    db.add(job)
    db.commit()

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 409
    assert "排队或处理中" in response.json()["detail"]


def test_run_match_rerun_clears_old_match_attrs(db, monkeypatch):
    from app.services.matcher import run_match

    upload = UploadFileRecord(filename="matcher-rerun.xlsx", platform="jd", row_count=1, status="done")
    db.add(upload)
    db.flush()
    raw = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="未匹配回音壁")
    job = CleanJobRecord(file_ids=[upload.id], rules={"dedup": True}, status="reviewing", row_in=1, row_out=1)
    db.add_all([raw, job])
    db.flush()
    cleaned = CleanedDataRecord(clean_job_id=job.id, raw_data_id=raw.id, platform="jd", month=202605, item_id="sb-1", item_name="未匹配回音壁")
    old_match = MatchResult(clean_job_id=job.id, raw_data_id=raw.id, match_status="matched", matched_by="auto", model_id=1)
    db.add_all([cleaned, old_match])
    db.flush()
    old_match_id = old_match.id
    db.add(MatchResultAttr(match_result_id=old_match_id, attr_name="尺寸", attr_value="旧", rule_id=None))
    db.commit()

    monkeypatch.setattr("app.services.matcher.audit_price", lambda match_db, match_result_ids, commit=True: {"audited": 0})

    result = run_match(db, job.id)

    assert result["total"] == 1
    assert db.query(MatchResultAttr).filter_by(match_result_id=old_match_id).count() == 0


def test_upsert_monthly_clean_task_clears_old_filtered_items_on_rerun(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add_all([
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id),
        FilteredItem(clean_job_id=job.id, raw_data_id=first_raw.id, matched_keyword="stale"),
    ])
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 2, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 200
    assert db.query(FilteredItem).filter_by(clean_job_id=job.id).count() == 0


def test_run_match_commit_false_passes_commit_false_to_audit_price(db, monkeypatch):
    from app.services.matcher import run_match

    model = ModelRecord(brand_code="SONY", model_code="HTA9", brand_name="索尼", model_name="HT-A9", category_code="soundbar")
    upload = UploadFileRecord(filename="audit-commit-false.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([model, upload])
    db.flush()
    raw = RawDataRecord(file_id=upload.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼 HTA9 回音壁", brand_raw="SONY")
    job = CleanJobRecord(file_ids=[upload.id], rules={"dedup": True}, status="reviewing", row_in=1, row_out=1)
    db.add_all([raw, job])
    db.flush()
    db.add(CleanedDataRecord(clean_job_id=job.id, raw_data_id=raw.id, platform="jd", month=202605, item_id="sb-1", item_name="索尼 HTA9 回音壁", brand_raw="SONY"))
    db.commit()
    audit_calls = []

    def fake_audit_price(match_db, match_result_ids, commit=True):
        audit_calls.append((list(match_result_ids), commit))
        return {"audited": len(match_result_ids)}

    monkeypatch.setattr("app.services.matcher.audit_price", fake_audit_price)

    result = run_match(db, job.id, commit=False)

    assert result["matched"] == 1
    assert len(audit_calls) == 1
    assert audit_calls[0][1] is False


def test_upsert_monthly_clean_task_preserves_existing_rules_when_not_provided(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    custom_rules = {"dedup": False, "custom": "keep"}
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules=custom_rules,
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 2, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 200
    assert response.json()["job"]["rules"] == custom_rules
    db.refresh(job)
    assert job.rules == custom_rules


def test_rerun_with_current_rules_allows_published_job(db):
    client = _make_client(db)
    job = CleanJobRecord(file_ids=[], status="published", row_in=1, row_out=1)
    db.add(job)
    db.flush()
    db.add(PublishJob(clean_job_id=job.id, status="done", published_count=1))
    db.commit()

    response = client.post(f"/api/clean/tasks/{job.id}/rerun-with-current-rules")

    assert response.status_code == 200
    assert response.json()["row_out"] == 0
    assert db.query(PublishJob).filter_by(clean_job_id=job.id).count() == 1


def test_rerun_with_current_rules_filters_rows_and_restores_manual_confirm(db):
    client = _make_client(db)
    category = Category(code="projector", name="投影仪")
    model = ModelRecord(brand_code="SONY", model_code="PX1", category_code="projector")
    upload = UploadFileRecord(filename="rerun.xlsx", platform="jd", status="done")
    db.add_all([category, model, upload])
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=2,
        row_out=2,
        category_code="projector",
        dispatch_category_code="projector",
    )
    db.add(job)
    db.flush()
    keep_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="keep-1", item_url="https://item.jd.com/keep-1.html", item_name="索尼投影仪 PX1", brand_raw="SONY")
    filter_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="filter-1", item_url="https://item.jd.com/filter-1.html", item_name="投影仪支架", brand_raw="配件")
    db.add_all([keep_raw, filter_raw])
    db.flush()
    db.add_all([
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=keep_raw.id, category_code="projector"),
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=filter_raw.id, category_code="projector"),
        CleanedDataRecord(clean_job_id=job.id, raw_data_id=keep_raw.id, platform="jd", item_id="keep-1", item_name="索尼投影仪 PX1", brand_raw="SONY"),
        CleanedDataRecord(clean_job_id=job.id, raw_data_id=filter_raw.id, platform="jd", item_id="filter-1", item_name="投影仪支架", brand_raw="配件"),
        MatchResult(clean_job_id=job.id, raw_data_id=keep_raw.id, model_id=model.id, match_status="confirmed", matched_by="manual", match_source="manual"),
        MatchResult(clean_job_id=job.id, raw_data_id=filter_raw.id, match_status="pending"),
        InterventionRule(name="配件过滤", category_code="projector", action="filter", priority=10, conditions={"item_name_contains_any": ["支架"]}),
    ])
    db.commit()

    response = client.post(f"/api/clean/tasks/{job.id}/rerun-with-current-rules")

    assert response.status_code == 200
    body = response.json()
    assert body["row_out"] == 1
    assert body["filtered_count"] == 1
    assert body["restored_confirmed_count"] == 1
    assert body["pending_count"] == 0
    assert db.query(FilteredItem).filter_by(clean_job_id=job.id).count() == 1
    restored = db.query(MatchResult).filter_by(clean_job_id=job.id, raw_data_id=keep_raw.id).one()
    assert restored.match_status == "confirmed"
    assert restored.model_id == model.id
    assert restored.matched_by == "manual"
    assert db.query(ItemUrlMapping).filter_by(platform="jd", item_id="keep-1").one().model_id == model.id


def test_rerun_with_current_rules_restores_manual_excluded_row(db):
    client = _make_client(db)
    category = Category(code="camera", name="摄像机")
    upload = UploadFileRecord(filename="rerun-excluded.xlsx", platform="jd", status="done")
    db.add_all([category, upload])
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        category_code="camera",
        dispatch_category_code="camera",
    )
    db.add(job)
    db.flush()
    raw = RawDataRecord(
        file_id=upload.id,
        platform="jd",
        item_id="excluded-1",
        item_url="https://item.jd.com/excluded-1.html",
        item_name="需要人工排除的摄像机",
        brand_raw="UNKNOWN",
    )
    db.add(raw)
    db.flush()
    reviewed_at = datetime(2026, 6, 1, 2, 3, 4)
    db.add_all([
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code="camera"),
        CleanedDataRecord(
            clean_job_id=job.id,
            raw_data_id=raw.id,
            platform="jd",
            item_id="excluded-1",
            item_url="https://item.jd.com/excluded-1.html",
            item_name="需要人工排除的摄像机",
            brand_raw="UNKNOWN",
        ),
        MatchResult(
            clean_job_id=job.id,
            raw_data_id=raw.id,
            match_status="excluded",
            matched_by="manual",
            match_source="manual",
            reviewed_at=reviewed_at,
            review_note="不属于本品类",
        ),
    ])
    db.commit()

    response = client.post(f"/api/clean/tasks/{job.id}/rerun-with-current-rules")

    assert response.status_code == 200
    body = response.json()
    assert body["restored_confirmed_count"] == 0
    assert body["restored_review_count"] == 1
    assert body["pending_count"] == 0
    restored = db.query(MatchResult).filter_by(clean_job_id=job.id, raw_data_id=raw.id).one()
    assert restored.match_status == "excluded"
    assert restored.model_id is None
    assert restored.matched_by == "manual"
    assert restored.match_source == "manual"
    assert restored.review_note == "不属于本品类"
    assert restored.reviewed_at == reviewed_at
    assert db.query(ItemUrlMapping).filter_by(platform="jd", item_id="excluded-1").first() is None


def test_rerun_with_current_rules_restores_manual_metadata_over_same_url_match(db):
    client = _make_client(db)
    category = Category(code="projector", name="投影仪")
    model = ModelRecord(brand_code="SONY", model_code="PX1", category_code="projector")
    upload = UploadFileRecord(filename="rerun-url.xlsx", platform="jd", status="done")
    db.add_all([category, model, upload])
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        category_code="projector",
        dispatch_category_code="projector",
    )
    db.add(job)
    db.flush()
    raw = RawDataRecord(
        file_id=upload.id,
        platform="jd",
        item_id="url-1",
        item_url="https://item.jd.com/url-1.html",
        item_name="索尼投影仪 PX1",
        brand_raw="SONY",
    )
    db.add(raw)
    db.flush()
    reviewed_at = datetime(2026, 6, 1, 2, 3, 4)
    db.add_all([
        CleanJobItemRecord(clean_job_id=job.id, raw_data_id=raw.id, category_code="projector"),
        CleanedDataRecord(
            clean_job_id=job.id,
            raw_data_id=raw.id,
            platform="jd",
            item_id="url-1",
            item_url="https://item.jd.com/url-1.html",
            item_name="索尼投影仪 PX1",
            brand_raw="SONY",
        ),
        ItemUrlMapping(
            platform="jd",
            item_id="url-1",
            item_url="https://item.jd.com/url-1.html",
            model_id=model.id,
            brand_code="SONY",
            source="match_confirm",
        ),
        MatchResult(
            clean_job_id=job.id,
            raw_data_id=raw.id,
            model_id=model.id,
            match_status="confirmed",
            matched_by="manual",
            match_source="manual",
            reviewed_at=reviewed_at,
            review_note="人工确认保留",
        ),
    ])
    db.commit()

    response = client.post(f"/api/clean/tasks/{job.id}/rerun-with-current-rules")

    assert response.status_code == 200
    body = response.json()
    assert body["restored_confirmed_count"] == 1
    assert body["matched_count"] == 1
    assert body["pending_count"] == 0
    restored = db.query(MatchResult).filter_by(clean_job_id=job.id, raw_data_id=raw.id).one()
    assert restored.match_status == "confirmed"
    assert restored.model_id == model.id
    assert restored.matched_by == "manual"
    assert restored.match_source == "manual"
    assert restored.review_note == "人工确认保留"
    assert restored.reviewed_at == reviewed_at
    mapping = db.query(ItemUrlMapping).filter_by(platform="jd", item_id="url-1").one()
    assert mapping.model_id == model.id
    assert mapping.source == "match_confirm"


def test_upsert_monthly_clean_task_rejects_blank_platform(db):
    client = _make_client(db)

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "   ",
        "month": 202605,
    })

    assert response.status_code == 422


def test_upsert_monthly_clean_task_rejects_invalid_month(db):
    client = _make_client(db)

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202613,
    })

    assert response.status_code == 422


def test_upsert_monthly_clean_task_rolls_back_failed_rerun_and_allows_retry(db, monkeypatch):
    client = _make_client(db, raise_server_exceptions=False)
    _create_monthly_pending_row(db, item_id="sb-1")

    def failing_run_clean(*args, **kwargs):
        raise RuntimeError("clean failed")

    monkeypatch.setattr("app.api.clean.run_clean", failing_run_clean)

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 500
    assert db.query(CleanJobRecord).filter_by(category_code="soundbar", platform="jd").count() == 0
    assert db.query(CleanJobItemRecord).filter_by(category_code="soundbar", platform="jd").count() == 0
    assert db.query(CleanedDataRecord).count() == 0
    assert db.query(MatchResult).count() == 0

    # This harness reuses a Session across requests; production get_db creates
    # a fresh one. Drop expired identities left by synchronize_session=False
    # before SQLite reuses the rolled-back/deleted job ID on the next request.
    db.expunge_all()

    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 1)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 1, "matched": 0})

    retry = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert retry.status_code == 200
    assert retry.json()["action"] == "created"
    assert db.query(CleanJobRecord).filter_by(category_code="soundbar", platform="jd").count() == 1
    assert db.query(CleanJobItemRecord).filter_by(category_code="soundbar", platform="jd").count() == 1


def test_upsert_monthly_clean_task_conflict_returns_409_when_same_scope_running(db, monkeypatch):
    """同（品类/平台/月份）范围已有任务在处理时，第二个请求直接 409，不撞库锁。"""
    client = _make_client(db)
    _create_monthly_pending_row(db, item_id="sb-1")

    key = _clean_scope_lock_key("soundbar", "jd", 202605)
    assert _acquire_clean_scope_lock(key)
    try:
        response = client.post("/api/clean/tasks/upsert-monthly", json={
            "category_code": "soundbar",
            "platform": "jd",
            "month": 202605,
        })
        assert response.status_code == 409
        assert "正在处理中" in response.json()["detail"]
    finally:
        _release_clean_scope_lock(key)

    # 锁释放后同一范围可以正常创建
    monkeypatch.setattr("app.api.clean.run_clean", lambda *args, **kwargs: 1)
    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 1, "matched": 0})
    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })
    assert response.status_code == 200
    assert response.json()["action"] == "created"


def test_upsert_monthly_clean_task_releases_scope_lock_on_failure(db, monkeypatch):
    """清洗失败后范围锁必须释放，否则后续创建会被自己残留的锁永久 409。"""
    client = _make_client(db, raise_server_exceptions=False)
    _create_monthly_pending_row(db, item_id="sb-1")

    def failing_run_clean(*args, **kwargs):
        raise RuntimeError("clean failed")

    monkeypatch.setattr("app.api.clean.run_clean", failing_run_clean)
    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })
    assert response.status_code == 500
    assert db.query(CleanJobRecord).filter_by(category_code="soundbar", platform="jd").count() == 0

    key = _clean_scope_lock_key("soundbar", "jd", 202605)
    assert _acquire_clean_scope_lock(key)
    _release_clean_scope_lock(key)


def test_upsert_monthly_clean_task_removes_job_when_match_fails_after_snapshot_commit(db, monkeypatch):
    """快照已提交、匹配阶段失败时，任务连同清洗产物被整单清理，保持「失败即无任务」。"""
    client = _make_client(db, raise_server_exceptions=False)
    _create_monthly_pending_row(db, item_id="sb-1")

    def fake_run_clean(*args, **kwargs):
        raw = db.query(RawDataRecord).first()
        db.add(CleanedDataRecord(clean_job_id=kwargs["clean_job_id"] if "clean_job_id" in kwargs else args[1], raw_data_id=raw.id, item_id="cleaned-1"))
        db.commit()
        return 1

    def failing_run_match(*args, **kwargs):
        raise RuntimeError("match failed")

    monkeypatch.setattr("app.api.clean.run_clean", fake_run_clean)
    monkeypatch.setattr("app.api.clean.run_match", failing_run_match)

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })
    assert response.status_code == 500
    assert db.query(CleanJobRecord).filter_by(category_code="soundbar", platform="jd").count() == 0
    assert db.query(CleanJobItemRecord).filter_by(category_code="soundbar", platform="jd").count() == 0
    assert db.query(CleanedDataRecord).filter_by(item_id="cleaned-1").count() == 0


def test_create_clean_task_conflict_returns_409_when_same_scope_running(db, monkeypatch):
    """派发创建任务：同品类/平台范围已有任务在处理时返回 409。"""
    client = _make_client(db, raise_server_exceptions=False)
    _create_monthly_pending_row(db, item_id="sb-1")

    key = _clean_scope_lock_key("soundbar", "jd")
    assert _acquire_clean_scope_lock(key)
    try:
        response = client.post("/api/clean/tasks", json={
            "category_code": "soundbar",
            "platform": "jd",
            "rules": {"dedup": True},
        })
        assert response.status_code == 409
        assert "正在处理中" in response.json()["detail"]
    finally:
        _release_clean_scope_lock(key)



def test_upsert_monthly_clean_task_clears_old_match_child_rows_on_rerun(db, monkeypatch):
    client = _make_client(db)
    first_raw, first_batch, first_upload = _create_monthly_pending_row(db, item_id="sb-1")
    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        row_in=1,
        row_out=1,
        task_name="回音壁 / jd / 202605",
        category_code="soundbar",
        platform="jd",
        source_scope={"months": [202605], "platforms": ["jd"], "dispatch_batch_ids": [first_batch.id], "file_ids": [first_upload.id]},
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(clean_job_id=job.id, raw_data_id=first_raw.id, category_code="soundbar", platform="jd", dispatch_batch_id=first_batch.id))
    old_cleaned = CleanedDataRecord(clean_job_id=job.id, raw_data_id=first_raw.id, item_id="old-cleaned")
    old_match = MatchResult(clean_job_id=job.id, raw_data_id=first_raw.id, match_status="matched", matched_by="auto", model_id=1)
    db.add_all([old_cleaned, old_match])
    db.flush()
    old_match_id = old_match.id
    db.add(MatchResultCandidate(match_result_id=old_match_id, model_id=1, match_source="s1", score=10, rank=1))
    db.commit()
    _create_monthly_pending_row(db, item_id="sb-2")

    monkeypatch.setattr("app.api.clean.run_match", lambda match_db, clean_job_id, **kwargs: {"total": 2, "matched": 0})

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "soundbar",
        "platform": "jd",
        "month": 202605,
    })

    assert response.status_code == 200
    assert db.query(MatchResult).filter_by(id=old_match_id).count() == 0
    assert db.query(MatchResultCandidate).filter_by(match_result_id=old_match_id).count() == 0
    assert db.query(MatchResultAttr).filter_by(match_result_id=old_match_id).count() == 0
    remaining_match_ids = {row.id for row in db.query(MatchResult.id).all()}
    assert all(
        candidate.match_result_id in remaining_match_ids
        for candidate in db.query(MatchResultCandidate).all()
    )
    assert all(
        attr.match_result_id in remaining_match_ids
        for attr in db.query(MatchResultAttr).all()
    )


def test_create_clean_task_endpoint_creates_snapshot_and_runs_clean_and_match(db, monkeypatch):
    client = _make_client(db)
    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename="router-task.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([category, upload])
    db.flush()

    raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    db.add(raw)
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="router"))
    db.commit()

    run_match_calls = []

    def fake_run_match(match_db, clean_job_id, **kwargs):
        run_match_calls.append(clean_job_id)
        return {"total": 1, "matched": 0}

    monkeypatch.setattr("app.api.clean.run_match", fake_run_match)

    response = client.post("/api/clean/tasks", json={
        "category_code": "router",
        "platform": "jd",
        "dispatch_batch_id": batch.id,
        "task_name": "路由器 第1批",
        "rules": {"dedup": True},
    })

    assert response.status_code == 200
    payload = response.json()
    assert payload["snapshot_count"] == 1
    assert payload["match_status"] == "done"
    assert payload["job"]["task_name"] == "路由器 第1批"
    assert payload["job"]["category_code"] == "router"
    assert payload["job"]["platform"] == "jd"
    assert payload["job"]["status"] == "reviewing"
    assert run_match_calls == [payload["job"]["id"]]
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=payload["job"]["id"]).count() == 1
    assert db.query(CleanedDataRecord).filter_by(clean_job_id=payload["job"]["id"]).count() == 1


def test_create_clean_task_endpoint_rejects_when_no_pending_rows(db):
    client = _make_client(db)

    response = client.post("/api/clean/tasks", json={
        "category_code": "router",
        "platform": "jd",
    })

    assert response.status_code == 400
    assert "没有可创建任务的数据" in response.json()["detail"]


def _create_pending_router_dispatch(db, filename="router-task-failure.xlsx"):
    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename=filename, platform="jd", row_count=1, status="done")
    db.add_all([category, upload])
    db.flush()
    raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    db.add(raw)
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code="router"))
    db.commit()
    return batch


def test_create_clean_task_endpoint_marks_job_failed_when_run_clean_raises(db, monkeypatch):
    client = _make_client(db, raise_server_exceptions=False)
    batch = _create_pending_router_dispatch(db, filename="router-clean-fails.xlsx")

    def fake_run_clean(failing_db, clean_job_id, *args, **kwargs):
        failing_db.add(CleanJobItemRecord(clean_job_id=None, raw_data_id=None, category_code=None))
        failing_db.flush()

    monkeypatch.setattr("app.api.clean.run_clean", fake_run_clean)

    response = client.post("/api/clean/tasks", json={
        "category_code": "router",
        "platform": "jd",
        "dispatch_batch_id": batch.id,
        "task_name": "路由器 第1批",
        "rules": {"dedup": True},
    })

    assert response.status_code == 500
    assert response.json()["detail"].startswith("创建清洗任务失败: ")
    job = db.query(CleanJobRecord).filter_by(task_name="路由器 第1批").one()
    assert job.status == "failed"
    assert db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).count() == 0
    pool_response = client.get(f"/api/clean/pool/summary?dispatch_batch_id={batch.id}")
    assert pool_response.status_code == 200
    assert pool_response.json()[0]["pending_count"] == 1


def test_create_clean_task_endpoint_marks_job_failed_when_run_match_raises(db, monkeypatch):
    client = _make_client(db, raise_server_exceptions=False)
    batch = _create_pending_router_dispatch(db, filename="router-match-fails.xlsx")

    def fake_run_match(failing_db, clean_job_id):
        failing_db.add(CleanJobItemRecord(clean_job_id=None, raw_data_id=None, category_code=None))
        failing_db.flush()

    monkeypatch.setattr("app.api.clean.run_match", fake_run_match)

    response = client.post("/api/clean/tasks", json={
        "category_code": "router",
        "platform": "jd",
        "dispatch_batch_id": batch.id,
        "task_name": "路由器 第1批",
        "rules": {"dedup": True},
    })

    assert response.status_code == 500
    assert response.json()["detail"].startswith("创建清洗任务失败: ")
    job = db.query(CleanJobRecord).filter_by(task_name="路由器 第1批").one()
    assert job.status == "failed"


def test_clean_job_snapshot_models_have_task_fields(db):
    file_record = UploadFileRecord(filename="router-snapshot.xlsx", platform="jd", row_count=1, status="done")
    db.add(file_record)
    db.flush()

    job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="created",
        task_name="路由器 2026-06-14 第1批",
        category_code="router",
        platform="jd",
        source_scope={"dispatch_batch_ids": [1], "file_ids": [9]},
    )
    db.add(job)
    db.flush()

    raw = RawDataRecord(file_id=file_record.id, platform="jd", item_name="测试路由器", item_id="sku-1")
    db.add(raw)
    db.flush()

    item = CleanJobItemRecord(
        clean_job_id=job.id,
        raw_data_id=raw.id,
        category_code="router",
        platform="jd",
        dispatch_batch_id=1,
    )
    db.add(item)
    db.commit()

    saved = db.query(CleanJobRecord).filter_by(id=job.id).one()
    assert saved.task_name == "路由器 2026-06-14 第1批"
    assert saved.category_code == "router"
    assert saved.platform == "jd"
    assert saved.source_scope == {"dispatch_batch_ids": [1], "file_ids": [9]}

    saved_item = db.query(CleanJobItemRecord).filter_by(clean_job_id=job.id).one()
    assert saved_item.raw_data_id == raw.id
    assert saved_item.category_code == "router"
    assert saved_item.platform == "jd"
    assert saved_item.dispatch_batch_id == 1


def test_clean_pool_summary_batch_scope_counts_only_batch_pending_items(db):
    from app.services.clean_task_snapshot import get_clean_pool_summary

    category = Category(code="router", name="路由器")
    first_upload = UploadFileRecord(filename="router-batch-1.xlsx", platform="jd", row_count=1, status="done")
    second_upload = UploadFileRecord(filename="router-batch-2.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([category, first_upload, second_upload])
    db.flush()

    first_raw = RawDataRecord(file_id=first_upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    second_raw = RawDataRecord(file_id=second_upload.id, platform="jd", item_id="sku-2", item_name="路由器2")
    db.add_all([first_raw, second_raw])
    db.flush()

    first_batch = DispatchBatch(file_id=first_upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    second_batch = DispatchBatch(file_id=second_upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add_all([first_batch, second_batch])
    db.flush()

    db.add_all([
        DispatchItem(batch_id=first_batch.id, raw_data_id=first_raw.id, category_code="router"),
        DispatchItem(batch_id=second_batch.id, raw_data_id=second_raw.id, category_code="router"),
    ])
    db.flush()

    job = CleanJobRecord(
        file_ids=[first_upload.id],
        rules={"dedup": True},
        status="reviewing",
        task_name="路由器 第1批",
        category_code="router",
        platform="jd",
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(
        clean_job_id=job.id,
        raw_data_id=first_raw.id,
        category_code="router",
        platform="jd",
        dispatch_batch_id=first_batch.id,
    ))
    db.commit()

    first_batch_rows = get_clean_pool_summary(db, dispatch_batch_id=first_batch.id)
    second_batch_rows = get_clean_pool_summary(db, dispatch_batch_id=second_batch.id)
    global_rows = get_clean_pool_summary(db)

    assert first_batch_rows == [{
        "category_code": "router",
        "category_name": "路由器",
        "platform": "jd",
        "current_batch_count": 1,
        "pending_count": 0,
        "active_job_count": 1,
    }]
    assert second_batch_rows == [{
        "category_code": "router",
        "category_name": "路由器",
        "platform": "jd",
        "current_batch_count": 1,
        "pending_count": 1,
        "active_job_count": 1,
    }]
    assert global_rows[0]["pending_count"] == 1


def test_clean_pool_summary_counts_pending_items_and_active_jobs(db):
    from app.models.schemas import Category, CleanJobItemRecord
    from app.services.clean_task_snapshot import get_clean_pool_summary

    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename="router.xlsx", platform="jd", row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    first_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    second_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-2", item_name="路由器2")
    db.add_all([first_raw, second_raw])
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()

    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=first_raw.id, category_code="router"),
        DispatchItem(batch_id=batch.id, raw_data_id=second_raw.id, category_code="router"),
    ])
    db.flush()

    job = CleanJobRecord(
        file_ids=[upload.id],
        rules={"dedup": True},
        status="reviewing",
        task_name="路由器 第1批",
        category_code="router",
        platform=None,
    )
    db.add(job)
    db.flush()
    db.add(CleanJobItemRecord(
        clean_job_id=job.id,
        raw_data_id=first_raw.id,
        category_code="router",
        platform="jd",
        dispatch_batch_id=batch.id,
    ))
    db.commit()

    rows = get_clean_pool_summary(db, dispatch_batch_id=batch.id)

    assert rows == [{
        "category_code": "router",
        "category_name": "路由器",
        "platform": "jd",
        "current_batch_count": 2,
        "pending_count": 1,
        "active_job_count": 1,
    }]


def test_create_category_task_locks_only_pending_snapshot_rows(db):
    from app.models.schemas import CleanJobItemRecord
    from app.services.clean_task_snapshot import create_category_task_snapshot

    upload = UploadFileRecord(filename="router.xlsx", platform="jd", row_count=2, status="done")
    db.add(upload)
    db.flush()

    first_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    second_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-2", item_name="路由器2")
    db.add_all([first_raw, second_raw])
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()

    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=first_raw.id, category_code="router"),
        DispatchItem(batch_id=batch.id, raw_data_id=second_raw.id, category_code="router"),
    ])
    db.commit()

    job, snapshot_count = create_category_task_snapshot(
        db,
        category_code="router",
        platform="jd",
        dispatch_batch_id=batch.id,
        task_name="路由器 第1批",
        rules={"dedup": True},
    )
    db.commit()

    assert snapshot_count == 2
    assert job.task_name == "路由器 第1批"
    assert job.category_code == "router"
    assert job.platform == "jd"
    assert job.source_scope == {"dispatch_batch_ids": [batch.id], "file_ids": [upload.id]}

    snapshot_raw_ids = [
        item.raw_data_id
        for item in db.query(CleanJobItemRecord)
        .filter(CleanJobItemRecord.clean_job_id == job.id)
        .order_by(CleanJobItemRecord.raw_data_id)
        .all()
    ]
    assert snapshot_raw_ids == [first_raw.id, second_raw.id]

    later_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-3", item_name="路由器3")
    db.add(later_raw)
    db.flush()
    db.add(DispatchItem(batch_id=batch.id, raw_data_id=later_raw.id, category_code="router"))
    db.commit()

    existing_snapshot_raw_ids = [
        item.raw_data_id
        for item in db.query(CleanJobItemRecord)
        .filter(CleanJobItemRecord.clean_job_id == job.id)
        .order_by(CleanJobItemRecord.raw_data_id)
        .all()
    ]
    assert existing_snapshot_raw_ids == [first_raw.id, second_raw.id]


def test_category_task_treats_duplicate_dispatch_rows_as_one_pending_item(db):
    from app.models.schemas import Category, CleanJobItemRecord
    from app.services.clean_task_snapshot import create_category_task_snapshot, get_clean_pool_summary

    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename="router-duplicate.xlsx", platform="jd", row_count=1, status="done")
    db.add_all([category, upload])
    db.flush()

    raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="sku-1", item_name="路由器1")
    db.add(raw)
    db.flush()

    first_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    second_batch = DispatchBatch(file_id=upload.id, status="done", total_rows=1, dispatched_rows=1, unmatched_rows=0)
    db.add_all([first_batch, second_batch])
    db.flush()
    db.add_all([
        DispatchItem(batch_id=first_batch.id, raw_data_id=raw.id, category_code="router"),
        DispatchItem(batch_id=second_batch.id, raw_data_id=raw.id, category_code="router"),
    ])
    db.commit()

    rows = get_clean_pool_summary(db)
    assert len(rows) == 1
    assert rows[0]["current_batch_count"] == 1
    assert rows[0]["pending_count"] == 1

    job, snapshot_count = create_category_task_snapshot(
        db,
        category_code="router",
        platform="jd",
        dispatch_batch_id=None,
        task_name="路由器 第1批",
        rules={"dedup": True},
    )
    db.commit()

    assert snapshot_count == 1
    snapshot_items = db.query(CleanJobItemRecord).filter(CleanJobItemRecord.clean_job_id == job.id).all()
    assert len(snapshot_items) == 1
    assert snapshot_items[0].raw_data_id == raw.id
    assert snapshot_items[0].category_code == "router"
    # 同一文件存在多个已完成批次时，以最新批次为准
    assert snapshot_items[0].dispatch_batch_id == second_batch.id


def test_clean_pool_summary_counts_active_jobs_for_matching_platform_or_all_platform(db):
    from app.models.schemas import Category
    from app.services.clean_task_snapshot import get_clean_pool_summary

    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename="router-platforms.xlsx", platform=None, row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    jd_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="jd-sku", item_name="京东路由器")
    tmall_raw = RawDataRecord(file_id=upload.id, platform="tmall", item_id="tmall-sku", item_name="天猫路由器")
    db.add_all([jd_raw, tmall_raw])
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=jd_raw.id, category_code="router"),
        DispatchItem(batch_id=batch.id, raw_data_id=tmall_raw.id, category_code="router"),
    ])
    db.flush()

    db.add_all([
        CleanJobRecord(
            file_ids=[upload.id],
            rules={"dedup": True},
            status="reviewing",
            task_name="京东路由器 第1批",
            category_code="router",
            platform="jd",
        ),
        CleanJobRecord(
            file_ids=[upload.id],
            rules={"dedup": True},
            status="reviewing",
            task_name="全平台路由器 第1批",
            category_code="router",
            platform=None,
        ),
    ])
    db.commit()

    rows = get_clean_pool_summary(db, dispatch_batch_id=batch.id)
    active_counts = {row["platform"]: row["active_job_count"] for row in rows}

    assert active_counts == {"jd": 2, "tmall": 1}


def test_clean_pool_summary_and_task_creation_handle_platform_aliases(db):
    from app.models.schemas import Category, CleanJobItemRecord
    from app.services.clean_task_snapshot import create_category_task_snapshot, get_clean_pool_summary

    category = Category(code="router", name="路由器")
    upload = UploadFileRecord(filename="router-aliases.xlsx", platform="京东", row_count=2, status="done")
    db.add_all([category, upload])
    db.flush()

    first_raw = RawDataRecord(file_id=upload.id, platform="JingDong", item_id="sku-1", item_name="路由器1")
    second_raw = RawDataRecord(file_id=upload.id, platform="京东", item_id="sku-2", item_name="路由器2")
    db.add_all([first_raw, second_raw])
    db.flush()

    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=first_raw.id, category_code="router"),
        DispatchItem(batch_id=batch.id, raw_data_id=second_raw.id, category_code="router"),
    ])
    db.commit()

    rows = get_clean_pool_summary(db, dispatch_batch_id=batch.id)

    assert rows == [{
        "category_code": "router",
        "category_name": "路由器",
        "platform": "jd",
        "current_batch_count": 2,
        "pending_count": 2,
        "active_job_count": 0,
    }]

    job, snapshot_count = create_category_task_snapshot(
        db,
        category_code="router",
        platform="京东",
        dispatch_batch_id=batch.id,
        task_name="京东路由器 第1批",
        rules={"dedup": True},
    )
    db.commit()

    assert snapshot_count == 2
    assert job.platform == "jd"
    snapshot_platforms = [
        item.platform
        for item in db.query(CleanJobItemRecord)
        .filter(CleanJobItemRecord.clean_job_id == job.id)
        .order_by(CleanJobItemRecord.raw_data_id)
        .all()
    ]
    assert snapshot_platforms == ["jd", "jd"]


def _seed_permission_clean_jobs(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    tv_job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        category_code="TV",
        platform="jd",
        task_name="电视清洗任务",
        row_in=1,
        row_out=1,
    )
    headphone_job = CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        category_code="headphone",
        platform="jd",
        task_name="耳机清洗任务",
        row_in=1,
        row_out=1,
    )
    db.add_all([tv_job, headphone_job])
    db.flush()
    db.add(CleanedDataRecord(
        clean_job_id=headphone_job.id,
        platform="jd",
        item_id="headphone-item",
        item_name="耳机商品",
    ))
    db.commit()
    return tv_job, headphone_job


def test_search_clean_tasks_filters_platform_case_insensitively(db):
    client = _make_client(db)
    db.add(Category(code="smart_lock", name="智能门锁", sort_order=1))
    db.add(CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        category_code="smart_lock",
        platform="TMALL",
        source_scope={"month": 202605},
        task_name="天猫智能门锁任务",
    ))
    db.commit()

    response = client.get("/api/clean/tasks/search", params={"platform": "tmall"})

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["platform"] == "TMALL"


def test_search_clean_tasks_filters_month_from_task_name_when_scope_is_empty(db):
    client = _make_client(db)
    db.add(Category(code="smart_lock", name="智能门锁", sort_order=1))
    db.add(CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        category_code="smart_lock",
        platform=None,
        source_scope=None,
        task_name="分发批次#68 / 品类：智能门锁（smart_lock） / 平台：TMALL / 月份：202605 / 文件：tm202605-1.csv",
    ))
    db.commit()

    response = client.get(
        "/api/clean/tasks/search",
        params={"category_code": "smart_lock", "month": 202605},
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["category_code"] == "smart_lock"
    assert payload[0]["month"] == 202605


def test_search_clean_tasks_uses_dispatch_category_when_category_code_missing(db):
    client = _make_client(db)
    db.add(Category(code="smart_lock", name="智能门锁", sort_order=1))
    db.add(CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        category_code=None,
        dispatch_category_code="smart_lock",
        platform="TMALL",
        source_scope={"month": 202605},
        task_name="分发批次#68 / 品类：智能门锁（smart_lock） / 平台：TMALL / 月份：202605 / 文件：tm202605-1.csv",
    ))
    db.commit()

    response = client.get(
        "/api/clean/tasks/search",
        params={"category_code": "smart_lock", "platform": "tmall", "month": 202605},
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["category_code"] == "smart_lock"
    assert payload[0]["category_name"] == "智能门锁"
    assert payload[0]["platform"] == "TMALL"
    assert payload[0]["month"] == 202605


def test_search_clean_tasks_is_not_limited_by_user_category_permissions(db):
    client = _make_client(db, current_user=DummyUser(category_permissions=["action_camera"]))
    db.add(Category(code="action_camera", name="运动相机", sort_order=1))
    db.add(Category(code="smart_lock", name="智能门锁", sort_order=2))
    db.add(CleanJobRecord(
        file_ids=[],
        rules={"dedup": True},
        status="done",
        category_code="smart_lock",
        platform="TMALL",
        source_scope={"month": 202605},
        task_name="智能门锁转移目标",
    ))
    db.commit()

    response = client.get(
        "/api/clean/tasks/search",
        params={"category_code": "smart_lock", "month": 202605},
    )

    assert response.status_code == 200
    payload = response.json()
    assert len(payload) == 1
    assert payload[0]["category_code"] == "smart_lock"
    assert payload[0]["category_name"] == "智能门锁"



def test_list_clean_jobs_filters_by_category_permissions(db):
    _seed_permission_clean_jobs(db)
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.get("/api/clean/jobs")

    assert response.status_code == 200
    payload = response.json()
    assert [job["category_code"] for job in payload] == ["TV"]


def test_preview_clean_job_hides_invisible_category(db):
    _, headphone_job = _seed_permission_clean_jobs(db)
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.get(f"/api/clean/jobs/{headphone_job.id}/preview")

    assert response.status_code == 404
    assert response.json()["detail"] == "清洗任务不存在"


def test_delete_clean_job_hides_invisible_category(db):
    _, headphone_job = _seed_permission_clean_jobs(db)
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.delete(f"/api/clean/jobs/{headphone_job.id}")

    assert response.status_code == 404
    assert response.json()["detail"] == "清洗任务不存在"
    assert db.get(CleanJobRecord, headphone_job.id).status == "done"


def test_search_clean_tasks_filters_by_category_permissions(db):
    _seed_permission_clean_jobs(db)
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.get("/api/clean/tasks/search")

    assert response.status_code == 200
    payload = response.json()
    assert [task["category_code"] for task in payload] == ["TV"]


def test_create_clean_task_rejects_invisible_category(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    db.commit()
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.post("/api/clean/tasks", json={
        "category_code": "headphone",
        "platform": "jd",
    })

    assert response.status_code == 403
    assert response.json()["detail"] == "无权限访问该品类"


def test_upsert_monthly_clean_task_rejects_invisible_category(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    db.commit()
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.post("/api/clean/tasks/upsert-monthly", json={
        "category_code": "headphone",
        "platform": "jd",
        "month": 202606,
    })

    assert response.status_code == 403
    assert response.json()["detail"] == "无权限访问该品类"


def test_run_clean_job_rejects_invisible_dispatch_category(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    db.commit()
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.post("/api/clean/run", json={
        "file_ids": [1],
        "dispatch_category_code": "headphone",
    })

    assert response.status_code == 403
    assert response.json()["detail"] == "无权限访问该品类"


def test_rerun_clean_task_hides_invisible_category(db):
    _, headphone_job = _seed_permission_clean_jobs(db)
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.post(f"/api/clean/tasks/{headphone_job.id}/rerun-with-current-rules")

    assert response.status_code == 404
    assert response.json()["detail"] == "清洗任务不存在"


def test_monthly_clean_pool_filters_by_category_permissions(db):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    upload = UploadFileRecord(filename="permission-pool.xlsx", platform="jd", row_count=2, status="done")
    db.add(upload)
    db.flush()
    tv_raw = RawDataRecord(file_id=upload.id, platform="jd", month=202606, item_id="tv", item_name="电视")
    headphone_raw = RawDataRecord(file_id=upload.id, platform="jd", month=202606, item_id="headphone", item_name="耳机")
    db.add_all([tv_raw, headphone_raw])
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=tv_raw.id, category_code="TV"),
        DispatchItem(batch_id=batch.id, raw_data_id=headphone_raw.id, category_code="headphone"),
    ])
    db.commit()
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.get("/api/clean/pool/monthly")

    assert response.status_code == 200
    assert [row["category_code"] for row in response.json()] == ["TV"]


def test_run_dispatch_batch_clean_only_creates_visible_category_jobs(db, monkeypatch):
    db.add_all([
        Category(code="TV", name="电视", sort_order=1),
        Category(code="headphone", name="耳机", sort_order=2),
    ])
    upload = UploadFileRecord(filename="permission-dispatch.xlsx", platform="jd", row_count=2, status="done")
    db.add(upload)
    db.flush()
    tv_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="tv", item_name="电视")
    headphone_raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="headphone", item_name="耳机")
    db.add_all([tv_raw, headphone_raw])
    db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2, unmatched_rows=0)
    db.add(batch)
    db.flush()
    db.add_all([
        DispatchItem(batch_id=batch.id, raw_data_id=tv_raw.id, category_code="TV"),
        DispatchItem(batch_id=batch.id, raw_data_id=headphone_raw.id, category_code="headphone"),
    ])
    db.commit()
    created_categories = []

    def fake_run(db_arg, file_id, rules, dispatch_batch_id, category_code):
        created_categories.append(category_code)
        job = CleanJobRecord(
            file_ids=[file_id],
            rules=rules,
            status="done",
            dispatch_batch_id=dispatch_batch_id,
            dispatch_category_code=category_code,
            category_code=category_code,
            platform="jd",
        )
        db_arg.add(job)
        db_arg.flush()
        return job

    monkeypatch.setattr("app.api.clean._run_clean_for_dispatch_category", fake_run)
    client = _make_client(db, current_user=DummyUser(category_permissions=["TV"]))

    response = client.post("/api/clean/run-dispatch-batch", json={"dispatch_batch_id": batch.id})

    assert response.status_code == 200
    assert created_categories == ["TV"]
    assert [job["category_code"] for job in response.json()["jobs"]] == ["TV"]


def test_list_clean_job_matched_returns_separated_groups(db):
    client = _make_client(db)
    soundbar = Category(code="soundbar", name="回音壁")
    db.add(soundbar)
    db.flush()
    upload = UploadFileRecord(filename="matched.xlsx", platform="jd", row_count=4, status="done")
    db.add(upload)
    db.flush()
    raw1 = RawDataRecord(file_id=upload.id, platform="jd", item_id="m1", item_name="映射商品A", brand_raw="SONY")
    raw2 = RawDataRecord(file_id=upload.id, platform="jd", item_id="m2", item_name="映射商品B")
    raw3 = RawDataRecord(file_id=upload.id, platform="jd", item_id="m3", item_name="干扰链接商品C")
    raw4 = RawDataRecord(file_id=upload.id, platform="jd", item_id="m4", item_name="干扰规则商品D")
    db.add_all([raw1, raw2, raw3, raw4])
    db.flush()
    job = CleanJobRecord(file_ids=[upload.id], rules={"dedup": True}, status="reviewing", row_in=4, row_out=2)
    db.add(job)
    db.flush()
    model = ModelRecord(brand_code="SONY", model_code="HT-A7000", category_code="soundbar")
    db.add(model)
    db.flush()
    rule = InterventionRule(name="赠品规则", category_code="soundbar", action="filter", conditions={"item_name_contains_any": ["赠品"]})
    db.add(rule)
    db.flush()
    db.add_all([
        MatchResult(clean_job_id=job.id, raw_data_id=raw1.id, model_id=model.id, match_status="url_matched", match_source="s0"),
        MatchResult(clean_job_id=job.id, raw_data_id=raw2.id, model_id=model.id, match_status="matched", match_source="s1"),
        MatchResult(clean_job_id=job.id, raw_data_id=raw3.id, model_id=None, match_status="pending", match_source=None),
        FilteredItem(
            clean_job_id=job.id,
            raw_data_id=raw3.id,
            matched_keyword="干扰链接库",
            intervention_rule_id=None,
            intervention_rule_name="干扰链接库",
            matched_reason="命中干扰链接库：https://example.com/bad",
        ),
        FilteredItem(
            clean_job_id=job.id,
            raw_data_id=raw4.id,
            matched_keyword="赠品规则",
            intervention_rule_id=rule.id,
            intervention_rule_name="赠品规则",
            matched_reason="命中规则「赠品规则」",
        ),
    ])
    db.commit()

    response = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "mapping"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["counts"]["mapping"] == 2
    assert payload["counts"]["interference_link"] == 1
    assert payload["counts"]["interference_archive"] == 1
    assert payload["total"] == 2
    assert {item["match_status"] for item in payload["items"]} == {"url_matched", "matched"}
    assert {item["item_name"] for item in payload["items"]} == {"映射商品A", "映射商品B"}

    response = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "interference_link"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["item_name"] == "干扰链接商品C"
    assert payload["items"][0]["intervention_rule_name"] == "干扰链接库"

    response = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "interference_archive"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["item_name"] == "干扰规则商品D"
    assert payload["items"][0]["intervention_rule_name"] == "赠品规则"

    response = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "mapping", "keyword": "商品B"})
    assert response.status_code == 200
    payload = response.json()
    assert payload["total"] == 1
    assert payload["items"][0]["item_name"] == "映射商品B"


def test_list_clean_job_matched_filters_by_price(db):
    client = _make_client(db)
    db.add(Category(code="soundbar", name="回音壁"))
    db.flush()
    upload = UploadFileRecord(filename="price.xlsx", platform="jd", row_count=3, status="done")
    db.add(upload)
    db.flush()
    raw_cheap = RawDataRecord(file_id=upload.id, platform="jd", item_id="p1", item_name="便宜商品", price=800)
    raw_mid = RawDataRecord(file_id=upload.id, platform="jd", item_id="p2", item_name="中价商品", price=2000)
    raw_high = RawDataRecord(file_id=upload.id, platform="jd", item_id="p3", item_name="高价商品", price=3000)
    db.add_all([raw_cheap, raw_mid, raw_high])
    db.flush()
    job = CleanJobRecord(file_ids=[upload.id], rules={"dedup": True}, status="reviewing", row_in=3, row_out=3)
    db.add(job)
    db.flush()
    model = ModelRecord(brand_code="SONY", model_code="HT-A7000", category_code="soundbar")
    db.add(model)
    db.flush()
    db.add_all([
        MatchResult(clean_job_id=job.id, raw_data_id=raw_cheap.id, model_id=model.id, match_status="matched", match_source="s1"),
        MatchResult(clean_job_id=job.id, raw_data_id=raw_mid.id, model_id=model.id, match_status="matched", match_source="s1"),
        MatchResult(clean_job_id=job.id, raw_data_id=raw_high.id, model_id=model.id, match_status="matched", match_source="s1"),
    ])
    db.commit()

    resp = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "mapping", "price_min": 1000})
    assert resp.status_code == 200
    assert {i["item_name"] for i in resp.json()["items"]} == {"中价商品", "高价商品"}

    resp = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "mapping", "price_max": 1000})
    assert resp.status_code == 200
    assert {i["item_name"] for i in resp.json()["items"]} == {"便宜商品"}

    resp = client.get(f"/api/clean/jobs/{job.id}/matched", params={"group": "mapping", "price_min": 1000, "price_max": 2500})
    assert resp.status_code == 200
    assert {i["item_name"] for i in resp.json()["items"]} == {"中价商品"}


def test_brand_rows_list_and_update(db):
    client = _make_client(db)
    db.add(Category(code="soundbar", name="回音壁"))
    db.add_all([
        BrandRecord(brand_code="SONY", brand_name="索尼"),
        BrandRecord(brand_code="JBL", brand_name="JBL"),
    ])
    upload = UploadFileRecord(filename="brand.xlsx", platform="jd", row_count=3, status="done")
    db.add(upload)
    db.flush()
    raw_no_model = RawDataRecord(file_id=upload.id, platform="jd", item_id="b1", item_name="无型号商品", brand_raw="某品牌")
    raw_model = RawDataRecord(file_id=upload.id, platform="jd", item_id="b2", item_name="有型号商品", brand_raw="SONY")
    raw_excluded = RawDataRecord(file_id=upload.id, platform="jd", item_id="b3", item_name="已排除商品", brand_raw="Sad")
    db.add_all([raw_no_model, raw_model, raw_excluded])
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id], rules={"dedup": True}, status="reviewing",
        row_in=3, row_out=3, category_code="soundbar",
    )
    db.add(job)
    db.flush()
    cd_no = CleanedDataRecord(raw_data_id=raw_no_model.id, clean_job_id=job.id, item_name="无型号商品", brand_std="某品牌")
    cd_yes = CleanedDataRecord(raw_data_id=raw_model.id, clean_job_id=job.id, item_name="有型号商品", brand_std="SONY")
    cd_excl = CleanedDataRecord(raw_data_id=raw_excluded.id, clean_job_id=job.id, item_name="已排除商品", brand_std="Sad")
    db.add_all([cd_no, cd_yes, cd_excl])
    db.flush()
    model = ModelRecord(brand_code="SONY", brand_name="索尼", model_code="HT-A7000", category_code="soundbar")
    db.add(model)
    db.flush()
    db.add_all([
        MatchResult(clean_job_id=job.id, raw_data_id=raw_model.id, model_id=model.id, match_status="matched", match_source="s1"),
        MatchResult(clean_job_id=job.id, raw_data_id=raw_no_model.id, model_id=None, match_status="pending", brand_identified=0),
        MatchResult(clean_job_id=job.id, raw_data_id=raw_excluded.id, model_id=None, match_status="excluded", matched_by="manual"),
    ])
    db.commit()

    # 默认（actionable）：排除已匹配/已人工确认/已排除，仅剩待确认行
    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows")
    assert resp.status_code == 200
    actionable_payload = resp.json()
    assert actionable_payload["total"] == 1
    assert [item["cleaned_data_id"] for item in actionable_payload["items"]] == [cd_no.id]
    assert actionable_payload["items"][0]["has_model"] is False
    assert actionable_payload["items"][0]["brand_identified"] == 0
    assert actionable_payload["items"][0]["editable"] is True

    # 全部数据行
    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"group": "all"})
    assert resp.status_code == 200
    all_payload = resp.json()
    assert all_payload["total"] == 3
    items = {item["cleaned_data_id"]: item for item in all_payload["items"]}
    assert items[cd_no.id]["brand_raw"] == "某品牌"
    assert items[cd_yes.id]["has_model"] is True
    assert items[cd_yes.id]["model_brand_code"] == "SONY"
    assert items[cd_yes.id]["editable"] is False
    assert items[cd_excl.id]["editable"] is False

    # 未识别品牌分组
    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"group": "unidentified_brand"})
    assert resp.status_code == 200
    assert [item["cleaned_data_id"] for item in resp.json()["items"]] == [cd_no.id]

    # 保存：仅未匹配型号且未排除的行可更新
    resp = client.patch(f"/api/clean/jobs/{job.id}/brand-rows", json={"items": [
        {"cleaned_data_id": cd_no.id, "brand_std": "JBL"},
        {"cleaned_data_id": cd_yes.id, "brand_std": "JBL"},
        {"cleaned_data_id": cd_excl.id, "brand_std": "JBL"},
    ]})
    assert resp.status_code == 200
    assert resp.json()["updated"] == 1
    db.refresh(cd_no)
    db.refresh(cd_yes)
    db.refresh(cd_excl)
    assert cd_no.brand_std == "JBL"
    assert cd_yes.brand_std == "SONY"
    assert cd_excl.brand_std == "Sad"

    resp = client.patch(f"/api/clean/jobs/{job.id}/brand-rows", json={"items": [
        {"cleaned_data_id": cd_no.id, "brand_std": "NOT_EXIST"},
    ]})
    assert resp.status_code == 400


def test_brand_rows_allows_manual_override_for_text_only(db):
    client = _make_client(db)
    db.add(Category(code="soundbar", name="回音壁"))
    db.add_all([
        BrandRecord(brand_code="SONY", brand_name="索尼"),
        BrandRecord(brand_code="JBL", brand_name="JBL"),
    ])
    upload = UploadFileRecord(filename="t.xlsx", platform="jd", row_count=1, status="done")
    db.add(upload)
    db.flush()
    raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="t1", item_name="URL待确认商品", brand_raw="某文本")
    db.add(raw)
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id], rules={"dedup": True}, status="reviewing",
        row_in=1, row_out=1, category_code="soundbar",
    )
    db.add(job)
    db.flush()
    cd = CleanedDataRecord(raw_data_id=raw.id, clean_job_id=job.id, item_name="URL待确认商品", brand_std="某文本")
    db.add(cd)
    db.flush()
    model = ModelRecord(brand_code="SONY", brand_name="索尼", model_code="M1", category_code="soundbar")
    db.add(model)
    db.flush()
    db.add(MatchResult(
        clean_job_id=job.id, raw_data_id=raw.id, model_id=model.id,
        match_status="text_only", match_source="s1",
    ))
    db.commit()

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows")
    assert resp.status_code == 200
    assert resp.json()["total"] == 1
    item = resp.json()["items"][0]
    assert item["has_model"] is True
    assert item["brand_std_manual"] is False
    assert item["editable"] is True

    resp = client.patch(f"/api/clean/jobs/{job.id}/brand-rows", json={"items": [
        {"cleaned_data_id": cd.id, "brand_std": "JBL"},
    ]})
    assert resp.status_code == 200
    assert resp.json()["updated"] == 1
    db.refresh(cd)
    assert cd.brand_std == "JBL"

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows")
    assert resp.json()["items"][0]["brand_std_manual"] is True


def test_brand_rows_exclude_search_sort(db):
    client = _make_client(db)
    db.add(Category(code="soundbar", name="回音壁"))
    upload = UploadFileRecord(filename="e.xlsx", platform="jd", row_count=2, status="done")
    db.add(upload)
    db.flush()
    raw1 = RawDataRecord(file_id=upload.id, platform="jd", item_id="e1", item_name="AAA音响", brand_raw="甲", shop_name="店A", sales_qty=10)
    raw2 = RawDataRecord(file_id=upload.id, platform="jd", item_id="e2", item_name="BBB音响", brand_raw="乙", shop_name="店B", sales_qty=5)
    db.add_all([raw1, raw2])
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id], rules={"dedup": True}, status="reviewing",
        row_in=2, row_out=2, category_code="soundbar",
    )
    db.add(job)
    db.flush()
    cd1 = CleanedDataRecord(raw_data_id=raw1.id, clean_job_id=job.id, item_name="AAA音响", brand_std="甲")
    cd2 = CleanedDataRecord(raw_data_id=raw2.id, clean_job_id=job.id, item_name="BBB音响", brand_std="乙")
    db.add_all([cd1, cd2])
    db.flush()
    db.add_all([
        MatchResult(clean_job_id=job.id, raw_data_id=raw1.id, model_id=None, match_status="pending"),
        MatchResult(clean_job_id=job.id, raw_data_id=raw2.id, model_id=None, match_status="pending"),
    ])
    db.commit()

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"search_by": "shop_name", "keyword": "店B"})
    assert resp.status_code == 200
    assert [i["raw_data_id"] for i in resp.json()["items"]] == [raw2.id]

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"sort_by": "sales_qty_desc"})
    assert [i["raw_data_id"] for i in resp.json()["items"]] == [raw1.id, raw2.id]

    resp = client.post(f"/api/clean/jobs/{job.id}/brand-rows/exclude", json={"cleaned_data_ids": [cd1.id, cd2.id]})
    assert resp.status_code == 200
    assert resp.json()["excluded"] == 2
    db.expire_all()
    assert db.query(MatchResult).filter_by(clean_job_id=job.id, raw_data_id=raw1.id).first().match_status == "excluded"

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows")
    assert resp.json()["total"] == 0


def test_brand_rows_search_brand_code_by_brand_name(db):
    client = _make_client(db)
    db.add(Category(code="soundbar", name="回音壁"))
    db.add(BrandRecord(brand_code="ONEPLUS", brand_name="一加"))
    upload = UploadFileRecord(filename="b.xlsx", platform="jd", row_count=1, status="done")
    db.add(upload)
    db.flush()
    raw = RawDataRecord(file_id=upload.id, platform="jd", item_id="b1", item_name="一加手机", brand_raw="一加")
    db.add(raw)
    db.flush()
    job = CleanJobRecord(
        file_ids=[upload.id], rules={"dedup": True}, status="reviewing",
        row_in=1, row_out=1, category_code="soundbar",
    )
    db.add(job)
    db.flush()
    db.add(CleanedDataRecord(raw_data_id=raw.id, clean_job_id=job.id, item_name="一加手机", brand_std="ONEPLUS"))
    db.flush()
    db.add(MatchResult(clean_job_id=job.id, raw_data_id=raw.id, model_id=None, match_status="pending", brand_identified=0))
    db.commit()

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"search_by": "brand_code", "keyword": "一加"})
    assert resp.status_code == 200
    assert [i["raw_data_id"] for i in resp.json()["items"]] == [raw.id]

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"search_by": "brand_code", "keyword": "ONEPLUS"})
    assert [i["raw_data_id"] for i in resp.json()["items"]] == [raw.id]

    resp = client.get(f"/api/clean/jobs/{job.id}/brand-rows", params={"search_by": "brand_code", "keyword": "不存在的品牌"})
    assert resp.json()["total"] == 0


def test_normalize_platform_aliases_for_overseas():
    from app.services.clean_task_snapshot import normalize_platform, platform_aliases_for

    assert normalize_platform("亚马逊") == "amazon"
    assert normalize_platform("AMAZON") == "amazon"
    assert normalize_platform("西皮") == "shopee"
    assert normalize_platform("Shopee") == "shopee"
    assert "亚马逊" in platform_aliases_for("amazon")
    assert "西皮" in platform_aliases_for("shopee")
