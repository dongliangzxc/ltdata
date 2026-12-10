"""Special download grants must never inherit the legacy empty=all category rule."""
import io
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest

from tests.test_dispatch_api import client_and_db  # reusable isolated real-router fixture
from app.api import dispatch_api, workbench_api, analytics_api
from app.core.auth_deps import get_current_user
from app.core.permissions import dispatch_export_category_codes
from app.models.schemas import Category, DispatchBatch, DispatchItem, RawDataRecord, UploadFileRecord, WorkbenchExportJob


def user(client, grants=None, categories=None, admin=0):
    current = SimpleNamespace(is_admin=admin, dispatch_export_categories=grants, category_permissions=categories)
    client.app.dependency_overrides[get_current_user] = lambda: current
    return current


@pytest.mark.parametrize("grants,categories,admin,expected", [
    (None, [], 0, []), ([], [], 0, []), (["headphone"], [], 0, ["headphone"]),
    (["headphone", "speaker"], ["speaker"], 0, ["speaker"]),
    (["gone"], [], 0, []), (None, ["speaker"], 1, None),
])
def test_grant_semantics(grants, categories, admin, expected):
    current = SimpleNamespace(is_admin=admin, dispatch_export_categories=grants, category_permissions=categories)
    assert dispatch_export_category_codes(current, ["headphone", "speaker"]) == expected


@pytest.mark.parametrize("grants", [None, [], ["gone"]])
def test_no_grant_denies_all_export_routes_without_mutation(client_and_db, grants):
    client, db = client_and_db
    db.add(Category(code="headphone", name="耳机"))
    job = WorkbenchExportJob(status="done", category_code="headphone", file_token="keep", filename="keep.xlsx")
    db.add(job); db.commit()
    path = Path(dispatch_api.DISPATCH_EXPORT_DIR) / "keep_keep.xlsx"
    path.write_bytes(b"must remain")
    user(client, grants)
    for method, url, body in [
        ("post", "/api/dispatch/export", {"month": 202612}),
        ("get", "/api/dispatch/export/jobs", None),
        ("get", f"/api/dispatch/export/jobs/{job.id}", None),
        ("get", "/api/dispatch/export/download/keep", None),
        ("delete", f"/api/dispatch/export/jobs/{job.id}", None),
        ("get", "/api/dispatch/batches/123/export?category_code=headphone", None),
    ]:
        result = client.request(method, url, **({"json": body} if body else {}))
        assert result.status_code == 403, result.text
    db.refresh(job)
    assert job.downloaders is None
    assert db.query(WorkbenchExportJob).count() == 1
    assert path.read_bytes() == b"must remain"
    # Existing management routes do not depend on this special grant.
    assert client.get("/api/dispatch/rules").status_code == 200
    assert client.get("/api/dispatch/batches").status_code == 200
    assert client.get("/api/dispatch/rule-coverage?months=202612").status_code == 200


@pytest.mark.parametrize("period,filters", [
    ("month", {"month": 202612}),
    ("month", {"month": 202612, "category_code": "   ", "platform": " jd "}),
    ("week", {"period_type": "week", "month": 202612, "weeks": [1]}),
])
def test_grant_only_scope_worker_file_revocation_and_legacy_jobs(client_and_db, monkeypatch, period, filters):
    client, db = client_and_db
    db.add_all([Category(code="headphone", name="耳机"), Category(code="speaker", name="音箱")])
    upload = UploadFileRecord(filename="scope.xlsx", platform="jd", status="done", row_count=2, period_type=period)
    db.add(upload); db.flush()
    batch = DispatchBatch(file_id=upload.id, status="done", total_rows=2, dispatched_rows=2)
    db.add(batch); db.flush()
    for code in ["headphone", "speaker"]:
        raw = RawDataRecord(file_id=upload.id, item_name=f"grant-{code}", platform="jd", month=202612, week_of_month=1 if period == "week" else 0)
        db.add(raw); db.flush()
        db.add(DispatchItem(batch_id=batch.id, raw_data_id=raw.id, category_code=code))
    db.commit()
    current = user(client, ["headphone"], ["headphone", "speaker"])
    queued = []
    class Thread:
        def __init__(self, target, args, **kwargs): self.target, self.args = target, args
        def start(self): queued.append(self)
    monkeypatch.setattr(dispatch_api, "threading", SimpleNamespace(Thread=Thread))
    assert client.post("/api/dispatch/export", json={**filters, "category_code": "speaker"}).status_code == 403
    assert client.post("/api/dispatch/export", json={**filters, "month": 202613}).status_code == 400
    created = client.post("/api/dispatch/export", json=filters)
    assert created.status_code == 202, created.text
    jid = created.json()["job_id"]
    job = db.get(WorkbenchExportJob, jid)
    assert job.params["allowed_category_codes"] == ["headphone"]
    assert job.status == "pending"
    queued[0].target(*queued[0].args)
    db.expire_all(); db.refresh(job)
    assert job.status == "done", job.error_msg
    response = client.get(f"/api/dispatch/export/download/{job.file_token}")
    assert response.status_code == 200
    workbook = openpyxl.load_workbook(io.BytesIO(response.content))
    cells = [v for sheet in workbook for row in sheet.values for v in row]
    assert "grant-headphone" in cells and "grant-speaker" not in cells
    workbook.close()
    # Alternative shared-table token endpoints must never serve dispatch exports.
    with pytest.raises(Exception) as denied:
        workbench_api.download_export(job.file_token, db)
    assert denied.value.status_code == 404
    with pytest.raises(Exception) as denied:
        analytics_api.download(job.file_token, db)
    assert denied.value.status_code == 404
    with pytest.raises(Exception) as denied:
        workbench_api.get_wb_export_job(jid, db)
    assert denied.value.status_code == 404
    file = Path(dispatch_api.DISPATCH_EXPORT_DIR) / f"{job.file_token}_{job.filename}"
    previous_downloaders = job.downloaders
    current.dispatch_export_categories = []
    assert client.get(f"/api/dispatch/export/download/{job.file_token}").status_code == 403
    assert client.delete(f"/api/dispatch/export/jobs/{jid}").status_code == 403
    assert file.exists()
    db.refresh(job); assert job.downloaders == previous_downloaders
    # Narrowed general permissions also revoke access, even if download grant remains.
    current.dispatch_export_categories = ["headphone"]
    current.category_permissions = ["speaker"]
    assert client.get(f"/api/dispatch/export/jobs/{jid}").status_code == 403
    current.category_permissions = []
    legacy = WorkbenchExportJob(status="done", params={"export_source": "dispatch"})
    mixed = WorkbenchExportJob(status="done", params={"export_source": "dispatch", "allowed_category_codes": ["headphone", "speaker"]})
    db.add_all([legacy, mixed]); db.commit()
    assert client.get(f"/api/dispatch/export/jobs/{legacy.id}").status_code == 403
    assert client.get(f"/api/dispatch/export/jobs/{mixed.id}").status_code == 403
    assert [x["job_id"] for x in client.get("/api/dispatch/export/jobs").json()["items"]] == [jid]
    assert client.delete(f"/api/dispatch/export/jobs/{jid}").status_code == 200
    assert not file.exists() and db.get(WorkbenchExportJob, jid) is None
