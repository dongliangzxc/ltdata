"""Exercise download authorization through the real application middleware."""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import app.main as main_module
from app.api.upload import _upload_download_job_out
from app.core.config import settings
from app.core.security import create_access_token
from app.models import database as database_module
from app.models.schemas import Base, UploadDownloadJob, UploadFileRecord, User


@pytest.fixture
def download_client(monkeypatch, tmp_path):
    engine = create_engine(
        "sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine)
    monkeypatch.setattr(main_module, "SessionLocal", Session)
    monkeypatch.setattr(database_module, "SessionLocal", Session)
    monkeypatch.setattr(settings, "UPLOAD_DIR", str(tmp_path))
    db = Session()
    db.add_all([
        User(username="data_user", hashed_password="unused", permissions=["data_management"]),
        User(username="other_user", hashed_password="unused", permissions=["product_management"]),
        User(username="disabled", hashed_password="unused", is_active=0, permissions=["data_management"]),
    ])
    upload = UploadFileRecord(filename="private.xlsx", status="done", row_count=1)
    db.add(upload)
    db.flush()
    job = UploadDownloadJob(
        file_id=upload.id, filename=upload.filename, status="done", progress=100,
        download_token="secret-for-this-file",
    )
    db.add(job)
    db.commit()
    (tmp_path / upload.filename).write_bytes(b"private-original")
    try:
        yield TestClient(main_module.app), db, job
    finally:
        db.close()
        Base.metadata.drop_all(engine)
        engine.dispose()


def _headers(username):
    return {"Authorization": f"Bearer {create_access_token(username)}"}


@pytest.mark.parametrize("token", [None, "", "wrong-token", "另一个下载口令"])
def test_anonymous_cannot_download_by_job_id_or_wrong_token(download_client, token):
    client, _db, job = download_client
    response = client.get(
        f"/api/upload/download-jobs/{job.id}/download",
        params={} if token is None else {"token": token},
    )
    assert response.status_code == 403
    assert response.content != b"private-original"


@pytest.mark.parametrize("username, status", [(None, 401), ("other_user", 403), ("disabled", 401)])
def test_job_status_cannot_disclose_secret_link_without_permission(download_client, username, status):
    client, _db, job = download_client
    response = client.get(
        f"/api/upload/download-jobs/{job.id}", headers=_headers(username) if username else {},
    )
    assert response.status_code == status
    assert job.download_token not in response.text


def test_authorized_user_gets_working_direct_download_link(download_client):
    client, _db, job = download_client
    headers = _headers("data_user")
    response = client.get(f"/api/upload/download-jobs/{job.id}", headers=headers)
    assert response.status_code == 200
    link = response.json()["download_url"]
    assert "token=" in link
    listed = client.get("/api/upload/download-jobs", headers=headers)
    assert listed.json()[0]["download_url"] == link
    downloaded = client.get(link)
    assert downloaded.status_code == 200
    assert downloaded.content == b"private-original"


def test_token_from_another_job_cannot_download_file(download_client):
    client, db, job = download_client
    other = UploadDownloadJob(
        file_id=job.file_id, filename=job.filename, status="done", download_token="other-secret",
    )
    db.add(other)
    db.commit()
    response = client.get(
        f"/api/upload/download-jobs/{job.id}/download", params={"token": other.download_token},
    )
    assert response.status_code == 403


def test_valid_token_cannot_download_unfinished_job(download_client):
    client, db, job = download_client
    link = _upload_download_job_out(job)["download_url"]
    job.status = "running"
    db.commit()
    assert client.get(link).status_code == 409


def test_deleted_job_invalidates_download_link(download_client):
    client, db, job = download_client
    link = _upload_download_job_out(job)["download_url"]
    db.delete(job)
    db.commit()
    assert client.get(link).status_code == 404
