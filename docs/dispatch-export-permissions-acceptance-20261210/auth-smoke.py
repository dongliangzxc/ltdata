"""Run auth tests alone using the QA-only portable password context."""
import os
from pathlib import Path
import sys
import tempfile
ROOT = Path(__file__).resolve().parents[2]
runtime = Path(tempfile.mkdtemp(prefix="luotu-grants-auth-"))
os.environ.update(DATABASE_URL=f"sqlite:///{runtime}/main.db", ANALYTICS_DATABASE_URL=f"sqlite:///{runtime}/analytics.db",
                  UPLOAD_DIR=str(runtime / "uploads"), EXPORT_DIR=str(runtime / "exports"))
sys.path.insert(0, str(ROOT / "backend"))
os.chdir(ROOT / "backend")
from app.core import security
from passlib.context import CryptContext
security.pwd_context = CryptContext(schemes=["pbkdf2_sha256"])
import pytest
sys.exit(pytest.main(["tests/test_auth_api.py", "tests/test_auth_downloads.py", "-q", "--tb=short"]))
