from datetime import datetime
from types import SimpleNamespace

import pytest

from app.api import dispatch_api
from app.api.dispatch_api import DispatchExportParams
from app.models.schemas import (
    ColumnTemplate,
    DispatchBatch,
    DispatchItem,
    RawDataRecord,
    UploadFileRecord,
    WorkbenchExportJob,
)


class NoopThread:
    def __init__(self, target=None, args=(), daemon=None):
        self.target = target
        self.args = args
        self.daemon = daemon

    def start(self):
        return None


def create_dispatch_export_job(payload, db):
    # Direct calls must supply the authenticated principal just as FastAPI does.
    return dispatch_api.create_dispatch_export_job(payload, db, SimpleNamespace(is_admin=1))


def _disable_export_thread(monkeypatch):
    monkeypatch.setattr(dispatch_api.threading, "Thread", NoopThread)


def _seed_dispatch_row(db, *, file_id, batch_id, raw_id, month, category_code="camera", platform="jd"):
    raw = RawDataRecord(
        id=raw_id,
        file_id=file_id,
        platform=platform,
        month=month,
        item_id=f"item-{raw_id}",
        item_name=f"商品 {raw_id}",
    )
    item = DispatchItem(
        batch_id=batch_id,
        raw_data_id=raw_id,
        category_code=category_code,
    )
    db.add_all([raw, item])


def _seed_latest_dispatch_data(db):
    template = ColumnTemplate(name="测试模板", module="sales", mapping={}, ignore_columns=[])
    db.add(template)
    db.flush()
    file_record = UploadFileRecord(
        filename="dispatch.xlsx",
        platform="jd",
        row_count=3,
        status="done",
        template_id=template.id,
    )
    db.add(file_record)
    db.flush()
    batch = DispatchBatch(file_id=file_record.id, status="done", total_rows=3, dispatched_rows=3, unmatched_rows=0)
    db.add(batch)
    db.flush()
    _seed_dispatch_row(db, file_id=file_record.id, batch_id=batch.id, raw_id=1, month=202601)
    _seed_dispatch_row(db, file_id=file_record.id, batch_id=batch.id, raw_id=2, month=202602)
    _seed_dispatch_row(db, file_id=file_record.id, batch_id=batch.id, raw_id=3, month=202603)
    db.commit()


def test_create_dispatch_export_accepts_multiple_months(db, monkeypatch):
    _seed_latest_dispatch_data(db)
    _disable_export_thread(monkeypatch)

    response = create_dispatch_export_job(
        DispatchExportParams(category_code="camera", months=[202602, 202601]),
        db,
    )

    assert response == {"job_id": 1, "status": "pending"}
    job = db.query(WorkbenchExportJob).filter(WorkbenchExportJob.id == response["job_id"]).first()
    assert job.month == 202601
    assert job.params == {"export_source": "dispatch", "month": 202601, "months": [202601, 202602]}


def test_create_dispatch_export_keeps_legacy_month_compatibility(db, monkeypatch):
    _seed_latest_dispatch_data(db)
    _disable_export_thread(monkeypatch)

    response = create_dispatch_export_job(
        DispatchExportParams(category_code="camera", month=202602),
        db,
    )

    job = db.query(WorkbenchExportJob).filter(WorkbenchExportJob.id == response["job_id"]).first()
    assert job.month == 202602
    assert job.params == {"export_source": "dispatch", "month": 202602, "months": [202602]}


def test_create_dispatch_export_rejects_invalid_months(db):
    _seed_latest_dispatch_data(db)

    with pytest.raises(dispatch_api.HTTPException) as exc_info:
        create_dispatch_export_job(DispatchExportParams(category_code="camera", months=[202613]), db)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "月份格式应为 YYYYMM"


def test_create_dispatch_export_rejects_empty_filters_with_empty_months(db):
    with pytest.raises(dispatch_api.HTTPException) as exc_info:
        create_dispatch_export_job(DispatchExportParams(months=[]), db)

    assert exc_info.value.status_code == 400
    assert exc_info.value.detail == "请选择品类、平台或月份后再导出"


def test_latest_dispatch_export_query_filters_multiple_months(db):
    _seed_latest_dispatch_data(db)

    rows = dispatch_api._latest_dispatch_export_query(db, "camera", None, [202601, 202603]).order_by(RawDataRecord.month).all()

    assert [raw.month for _item, raw, _file, _template in rows] == [202601, 202603]


def test_dispatch_export_job_out_includes_months_for_new_and_legacy_jobs(db):
    new_job = WorkbenchExportJob(
        id=1,
        status="pending",
        progress=0,
        category_code="camera",
        platform="jd",
        month=202601,
        params={"months": [202601, 202602], "month": 202601},
        created_at=datetime.utcnow(),
    )
    legacy_job = WorkbenchExportJob(
        id=2,
        status="pending",
        progress=0,
        category_code="camera",
        platform="jd",
        month=202603,
        created_at=datetime.utcnow(),
    )

    assert dispatch_api._dispatch_export_job_out(new_job)["months"] == [202601, 202602]
    assert dispatch_api._dispatch_export_job_out(legacy_job)["months"] == [202603]


def test_delete_dispatch_export_job_removes_record_and_file(db, tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch_api, "DISPATCH_EXPORT_DIR", tmp_path)
    job = WorkbenchExportJob(
        status="done",
        progress=100,
        category_code="camera",
        platform="jd",
        month=202606,
        file_token="delete-token",
        filename="分发结果_camera_jd_202606.xlsx",
        created_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    export_file = tmp_path / f"{job.file_token}_{job.filename}"
    export_file.write_bytes(b"export")

    admin = type("UserStub", (), {"is_admin": 1})()
    response = dispatch_api.delete_dispatch_export_job(job.id, db, admin)

    assert response == {"ok": True}
    assert db.query(WorkbenchExportJob).filter(WorkbenchExportJob.id == job.id).first() is None
    assert not export_file.exists()


def test_delete_dispatch_export_job_allows_missing_file(db, tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch_api, "DISPATCH_EXPORT_DIR", tmp_path)
    job = WorkbenchExportJob(
        status="done",
        progress=100,
        file_token="missing-token",
        filename="missing.xlsx",
        params={"export_source": "dispatch"},
        created_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)

    admin = type("UserStub", (), {"is_admin": 1})()
    response = dispatch_api.delete_dispatch_export_job(job.id, db, admin)

    assert response == {"ok": True}
    assert db.query(WorkbenchExportJob).filter(WorkbenchExportJob.id == job.id).first() is None


def test_delete_dispatch_export_job_returns_404_for_missing_job(db):
    with pytest.raises(dispatch_api.HTTPException) as exc_info:
        admin = type("UserStub", (), {"is_admin": 1})()
        dispatch_api.delete_dispatch_export_job(999999, db, admin)

    assert exc_info.value.status_code == 404
    assert exc_info.value.detail == "导出任务不存在"


def test_dispatch_export_job_out_includes_downloaders_and_last_download_at():
    job = WorkbenchExportJob(
        id=123,
        status="done",
        progress=100,
        category_code="camera",
        platform="jd",
        month=202607,
        params={"months": [202607]},
        file_token="token-123",
        filename="export.xlsx",
        downloaders=["张三", "李四"],
        last_download_at=datetime(2026, 7, 30, 10, 20, 30),
        created_at=datetime(2026, 7, 30, 9, 0, 0),
        finished_at=datetime(2026, 7, 30, 9, 5, 0),
    )

    payload = dispatch_api._dispatch_export_job_out(job)

    assert payload["downloaders"] == ["张三", "李四"]
    assert payload["last_download_at"] is not None
    assert payload["download_url"] == "/api/dispatch/export/download/token-123"


def test_download_dispatch_export_deduplicates_downloader_names(db, tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch_api, "DISPATCH_EXPORT_DIR", tmp_path)
    job = WorkbenchExportJob(
        status="done",
        progress=100,
        category_code="camera",
        file_token="dedupe-token",
        filename="dedupe.xlsx",
        downloaders=[],
        created_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
    )
    db.add(job)
    db.commit()
    (tmp_path / "dedupe-token_dedupe.xlsx").write_bytes(b"export-bytes")

    user = type("UserStub", (), {"username": "alice", "name": "张三", "is_admin": 1})()

    first = dispatch_api.download_dispatch_export("dedupe-token", db, user)
    assert first.filename == "dedupe.xlsx"
    db.refresh(job)
    first_download_at = job.last_download_at
    assert job.downloaders == ["张三"]

    dispatch_api.download_dispatch_export("dedupe-token", db, user)
    db.refresh(job)

    assert job.downloaders == ["张三"]
    assert job.last_download_at >= first_download_at


def test_download_dispatch_export_records_each_unique_downloader(db, tmp_path, monkeypatch):
    monkeypatch.setattr(dispatch_api, "DISPATCH_EXPORT_DIR", tmp_path)
    job = WorkbenchExportJob(
        status="done",
        progress=100,
        category_code="camera",
        file_token="multi-token",
        filename="multi.xlsx",
        downloaders=[],
        created_at=datetime.utcnow(),
        finished_at=datetime.utcnow(),
    )
    db.add(job)
    db.commit()
    (tmp_path / "multi-token_multi.xlsx").write_bytes(b"export-bytes")

    alice = type("UserStub", (), {"username": "alice", "name": "张三", "is_admin": 1})()
    bob = type("UserStub", (), {"username": "bob", "name": "李四", "is_admin": 1})()
    fallback = type("UserStub", (), {"username": "carol", "name": None, "is_admin": 1})()

    dispatch_api.download_dispatch_export("multi-token", db, alice)
    dispatch_api.download_dispatch_export("multi-token", db, bob)
    dispatch_api.download_dispatch_export("multi-token", db, fallback)
    db.refresh(job)

    assert job.downloaders == ["张三", "李四", "carol"]
    assert job.last_download_at is not None


@pytest.mark.parametrize('platform', ['jd', 'JD', ' jd '])
def test_dispatch_export_platform_case_matches_coverage(db, platform):
    """Historical uppercase raw platforms must agree with lowercased coverage."""
    _seed_latest_dispatch_data(db)
    rows = db.query(RawDataRecord).order_by(RawDataRecord.id).all()
    rows[0].platform = 'JD'
    rows[1].platform = 'jd'
    rows[2].platform = 'tmall'
    db.commit()
    query = dispatch_api._latest_dispatch_export_query(db, 'camera', platform)
    assert {raw.id for _, raw, _, _ in query.all()} == {1, 2}
    assert dispatch_api._latest_dispatch_export_query(
        db, None, platform, allowed_category_codes=['speaker'],
    ).count() == 0
