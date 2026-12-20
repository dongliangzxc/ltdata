"""Rerun import tests with the pre-change version of the sole changed API module."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

root = Path(__file__).resolve().parents[2]
out = Path(os.environ["QA_OUTPUT_DIR"])
source = root/"outputs/clean-brand-only-20261220/before/models_api.py"
assert source.exists()
with tempfile.TemporaryDirectory(prefix="luotu-clean-brand-import-") as temp:
    backend = Path(temp)/"backend"
    shutil.copytree(root/"backend/app",backend/"app",ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(source, backend/"app/api/models_api.py")
    (backend/"tests").symlink_to(root/"backend/tests",target_is_directory=True)
    shutil.copyfile(root/"backend/pyproject.toml",backend/"pyproject.toml")
    sys.exit(subprocess.call([sys.executable,root/"docs/overseas-fuzzy-acceptance-20261213/run-tests.py",backend,
                              out/"import-baseline.xml","tests/test_models_import_p10.py","tests/test_model_import_batches.py"]))
