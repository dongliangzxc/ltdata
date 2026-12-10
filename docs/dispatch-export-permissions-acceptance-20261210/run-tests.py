"""Run every backend test using disposable SQLite databases and file directories."""
import os
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
backend = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "backend"
report = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else ROOT / "outputs/dispatch-export-permissions-20261210/backend-junit.xml"
runtime = Path(tempfile.mkdtemp(prefix="luotu-dispatch-grants-tests-"))
os.environ.update(DATABASE_URL=f"sqlite:///{runtime}/main.db", ANALYTICS_DATABASE_URL=f"sqlite:///{runtime}/analytics.db",
                  UPLOAD_DIR=str(runtime / "uploads"), EXPORT_DIR=str(runtime / "exports"),
                  CLEAN_BACKGROUND_ENABLED="false", LLM_ENABLED="false", OPENCODE_API_KEY="")
sys.path.insert(0, str(backend))
os.chdir(backend)
from app.models.database import Base, engine
from app.models import schemas
Base.metadata.create_all(engine)
import pytest
sys.exit(pytest.main(["tests/", "-q", "--tb=short", "--junitxml=" + str(report)]))
