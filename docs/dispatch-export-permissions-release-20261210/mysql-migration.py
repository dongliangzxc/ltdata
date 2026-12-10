"""Exact p86→p87 and rollback, using only disposable loopback-forwarded MySQL."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
runtime = Path(tempfile.mkdtemp(prefix="luotu-grants-mysql-test-"))
url = "mysql+pymysql://root:disposable-grants-only@127.0.0.1:13387/dispatch_grants_qa"
os.environ.update(DATABASE_URL=url, ANALYTICS_DATABASE_URL=url, UPLOAD_DIR=str(runtime / "uploads"), EXPORT_DIR=str(runtime / "exports"))
sys.path.insert(0, str(ROOT / "backend"))
from app.models.database import engine, SessionLocal
from app.models.schemas import User, Category
from app.core import security
from passlib.context import CryptContext
from sqlalchemy import MetaData, Table, text, inspect
from alembic import command
from alembic.config import Config
security.pwd_context = CryptContext(schemes=["pbkdf2_sha256"])
assert engine.url.host == "127.0.0.1" and engine.url.database == "dispatch_grants_qa"
for attempt in range(45):
    try:
        with engine.connect() as c: c.execute(text("SELECT 1"))
        break
    except Exception:
        if attempt == 44: raise
        time.sleep(1)
metadata = MetaData()
old_users = Table("users", metadata, *(c._copy() for c in User.__table__.columns if c.name != "dispatch_export_categories"))
metadata.create_all(engine)
Category.__table__.create(engine)
with engine.begin() as c:
    c.execute(old_users.insert(), [
        {"username": "mysql_admin", "hashed_password": security.hash_password("LocalAudit123!"), "is_admin": 1, "is_active": 1, "permissions": [], "category_permissions": []},
        {"username": "mysql_reader", "hashed_password": security.hash_password("LocalAudit123!"), "is_admin": 0, "is_active": 1, "permissions": ["data_management"], "category_permissions": []},
    ])
config = Config(str(ROOT / "backend/alembic.ini"))
config.set_main_option("script_location", str(ROOT / "backend/alembic"))
command.stamp(config, "p86a1b2c3d4e5")
command.upgrade(config, "head")
with SessionLocal() as db:
    assert db.execute(text("SELECT version_num FROM alembic_version")).scalar() == "p87a1b2c3d4e5"
    assert db.query(User).filter(User.dispatch_export_categories.is_not(None)).count() == 0
    db.add(Category(code="headphone", name="耳机")); db.commit()
from fastapi.testclient import TestClient
from app.main import app
client = TestClient(app)
logged = client.post("/api/auth/login", json={"username": "mysql_admin", "password": "LocalAudit123!"})
assert logged.status_code == 200, logged.text
headers = {"Authorization": "Bearer " + logged.json()["data"]["access_token"]}
users = client.get("/api/users", headers=headers).json()["data"]
reader = next(u for u in users if u["username"] == "mysql_reader")
assert reader["dispatch_export_categories"] == []
response = client.patch(f"/api/users/{reader['id']}", json={"dispatch_export_categories": ["headphone", "headphone"]}, headers=headers)
assert response.status_code == 200 and response.json()["data"]["dispatch_export_categories"] == ["headphone"]
assert client.patch(f"/api/users/{reader['id']}", json={"dispatch_export_categories": ["missing"]}, headers=headers).status_code == 422
assert client.patch(f"/api/users/{reader['id']}", json={"dispatch_export_categories": []}, headers=headers).status_code == 200
before = [(u["id"], u["username"]) for u in client.get("/api/users", headers=headers).json()["data"]]
command.downgrade(config, "p86a1b2c3d4e5")
assert "dispatch_export_categories" not in {c["name"] for c in inspect(engine).get_columns("users")}
with engine.connect() as c:
    assert list(c.execute(text("SELECT id,username FROM users ORDER BY id"))) == before
command.upgrade(config, "head")
with SessionLocal() as db:
    assert db.query(User).count() == 2
    assert all(u.dispatch_export_categories is None for u in db.query(User).all())
    version = db.execute(text("SELECT VERSION()")).scalar()
print(json.dumps({"mysqlVersion": version, "database": "disposable dispatch_grants_qa", "upgrade": "p86→p87", "defaultDenyExistingUsers": True,
    "grantRoundTripAndValidation": True, "revoke": True, "downgradePreservesUsers": True, "reupgrade": True}, ensure_ascii=False))
