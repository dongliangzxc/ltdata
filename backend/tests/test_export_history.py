"""Product history, authenticated downloads and existing-file compatibility."""
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest
from alembic.migration import MigrationContext
from alembic.operations import Operations
from openpyxl import Workbook
from sqlalchemy import create_engine, inspect

from app.api import export as api
from app.core.config import settings
from app.models.schemas import (
    Category, CleanedDataRecord, CleanJobItemRecord, CleanJobRecord, ExportDownload, ExportJob, RawDataRecord,
)
from tests.test_export_api import client, db, disable_export_thread


def seed(db, **kwargs):
    task = CleanJobRecord(category_code="headphone", status="done", **kwargs)
    db.add(task)
    db.flush()
    job = ExportJob(clean_job_id=task.id, status="done", filename="report.xlsx", token="report")
    db.add(job)
    db.commit()
    return task, job


def test_legacy_list_detail_and_raw_fallback_are_task_local(client, db):
    db.add(Category(code="headphone", name="耳机"))
    task, job = seed(db, source_scope={"months": ["unknown", None, 202613]})
    for i, (month, platform) in enumerate([(202610, "jd"), (202611, "tmall"), (202612, "other")]):
        raw = RawDataRecord(file_id=1, item_id=str(i), month=month, platform=platform)
        db.add(raw)
        db.flush()
        if i < 2:
            db.add(CleanJobItemRecord(clean_job_id=task.id, raw_data_id=raw.id, category_code="headphone"))
    db.commit()
    detail = client.get(f"/api/export/jobs/{job.id}").json()
    assert detail["months"] == [202610, 202611] and detail["platforms"] == ["jd", "tmall"]
    assert detail["category_name"] == "耳机" and detail["downloaders"] == []
    assert client.get("/api/export/jobs").json()["data"] == [detail]
    assert client.get(f"/api/export/jobs?clean_job_id={task.id}").json()["data"] == [detail]
    db.refresh(job)
    assert job.months is None and job.category_code is None


def test_pre_snapshot_history_uses_only_its_cleaned_rows(client, db):
    task, job = seed(db)
    db.add(CleanedDataRecord(clean_job_id=task.id, month=202611, platform="jd"))
    db.commit()
    item = client.get(f"/api/export/jobs/{job.id}").json()
    assert item["months"] == [202611] and item["platforms"] == ["jd"]


@pytest.mark.parametrize("week", [0, 3, 202701])
def test_worker_freezes_scope_and_does_not_count_creator(client, db, monkeypatch, week):
    task, job = seed(db, platform="jd", week_of_month=week, source_scope={"month": "202612"})
    task_id, job_id = task.id, job.id
    job.status = "pending"
    db.commit()
    monkeypatch.setattr(api, "SessionLocal", lambda: db)
    monkeypatch.setattr(api, "export_match_job", lambda *args: [
        dict(filename="ok.xlsx", token="ok", rows=1, pending_rows=0)])
    api._run_export_thread(job_id)
    task = db.get(CleanJobRecord, task_id)
    task.platform, task.source_scope, task.week_of_month = "tmall", {"months": [202501]}, 0
    db.commit()
    row = client.get(f"/api/export/jobs/{job_id}").json()
    assert row["status"] == "done" and row["downloaders"] == []
    assert row["months"] == [202612] and row["platforms"] == ["jd"]
    assert row["period_type"] == ("week" if week else "month")
    assert row["weeks"] == ([week] if week else [])


def test_orphan_and_mismatched_scope_never_expose_token_or_names(client, db):
    task, job = seed(db, platform="jd")
    orphan = ExportJob(clean_job_id=9999, token="missing", status="done", filename="gone.xlsx")
    job.category_code = "invisible"
    db.add(orphan)
    db.commit()
    for record in [orphan, job]:
        assert client.get(f"/api/export/jobs?clean_job_id={record.clean_job_id}").json()["data"] == []
        assert client.get(f"/api/export/jobs/{record.id}").status_code == 403
        assert client.get(f"/api/export/download/{record.token}").status_code == 403
    job.category_code = "headphone"
    task.category_code = "invisible"
    db.commit()
    assert client.get(f"/api/export/jobs?clean_job_id={task.id}").status_code == 403
    assert client.get(f"/api/export/jobs/{job.id}").status_code == 403
    assert client.get("/api/export/jobs").json()["data"] == []
    client.current_user["value"].is_admin = 1
    assert len(client.get("/api/export/jobs").json()["data"]) == 2
    assert db.query(ExportDownload).count() == 0


def test_only_valid_file_download_records_user_once(client, db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "EXPORT_DIR", str(tmp_path))
    task, job = seed(db, source_scope={"months": [202612]}, platform="jd")
    other = ExportJob(clean_job_id=task.id, status="done")
    db.add(other)
    db.commit()
    url = "/api/export/download/report"
    assert client.get(url).status_code == 404
    book = Workbook()
    file = tmp_path / "report_report.xlsx"
    book.save(file)
    assert client.get(url).status_code == 409
    book.active.append(["产品系列", "型号", "调整后价格"])
    book.save(file)
    for status in ["error", "pending", "running"]:
        job.status = status
        db.commit()
        assert client.get(url).status_code == 404
    assert not db.query(ExportDownload).count()
    job.status = "done"
    db.commit()
    assert client.get(url, headers={"Range": "bytes=99999999-"}).status_code == 416
    assert not db.query(ExportDownload).count()
    for uid, name in [(1, " 小李 "), (1, "小李"), (2, " "), (3, "小李")]:
        client.current_user["value"] = SimpleNamespace(id=uid, username=f"u{uid}", name=name, is_admin=1)
        assert client.get(url).content == file.read_bytes()
    rows = {j["id"]: j for j in client.get("/api/export/jobs").json()["data"]}
    assert rows[job.id]["downloaders"] == ["小李（u1）", "u2", "小李（u3）"]
    assert rows[other.id]["downloaders"] == []
    assert db.query(ExportDownload).count() == 3


def test_download_migration_preserves_existing_exports():
    path = Path(__file__).parents[1] / "alembic/versions/export_downloads_20261224.py"
    spec = importlib.util.spec_from_file_location("history_migration", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    with create_engine("sqlite://").begin() as conn:
        conn.exec_driver_sql("CREATE TABLE export_jobs (id INTEGER PRIMARY KEY)")
        conn.exec_driver_sql("INSERT INTO export_jobs VALUES (9)")
        with Operations.context(MigrationContext.configure(conn)):
            module.upgrade()
            module.upgrade()
            assert inspect(conn).get_unique_constraints("export_downloads")[0]["column_names"] == ["job_id", "user_id"]
            module.downgrade()
        assert not inspect(conn).has_table("export_downloads")
        assert conn.exec_driver_sql("SELECT id FROM export_jobs").scalar_one() == 9
