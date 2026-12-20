"""Run URL import, coefficient, export, publisher and migration tests on disposable SQLite."""
import os
import sys
import tempfile
from pathlib import Path

import pytest

root = Path(__file__).resolve().parents[2]
backend = Path(os.environ.get("QA_BACKEND", root / "backend"))
os.chdir(backend)
sys.path.insert(0, str(backend))
with tempfile.TemporaryDirectory(prefix="luotu-coefficient-") as runtime:
    os.environ.update(
        DATABASE_URL=f"sqlite:///{runtime}/main.db",
        ANALYTICS_DATABASE_URL=f"sqlite:///{runtime}/analytics.db",
        UPLOAD_DIR=f"{runtime}/uploads", EXPORT_DIR=f"{runtime}/exports",
        CLEAN_BACKGROUND_ENABLED="false", LLM_ENABLED="false", TRANSLATION_ENABLED="false",
    )
    from app.models.database import Base, engine
    from app.models import schemas
    Base.metadata.create_all(engine)
    sys.exit(pytest.main([
        "tests/test_match_bulk_correction.py", "tests/test_sales_coefficient_migration.py",
        "tests/test_publisher.py", "tests/test_match_api.py::test_patch_coefficient_sets_updates_and_clears_quantity_preview",
        "tests/test_match_api.py::test_sales_coefficient_persistence_precision_supports_dynamic_range",
        "tests/test_match_api.py::test_patch_coefficient_validation_uses_adjusted_sales_storage_limit",
        "-q", "--tb=short", *sys.argv[1:]
    ]))
