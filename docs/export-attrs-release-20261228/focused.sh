#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
export QA_OUTPUT_DIR="${O:?}/focused"
export PYTHONPATH=${QA_BCRYPT4:-"$HOME/.cache/uv/wheels-v7/pypi/bcrypt/4.0.1-cp36-abi3-macosx_10_10_universal2"}
backend/.venv/bin/python -c 'import bcrypt; print(bcrypt.__version__); assert bcrypt.__version__=="4.0.1"'
cd backend
.venv/bin/python ../docs/export-history-20261224/run-tests.py tests/test_export*.py tests/test_camera_export_specs.py tests/test_model_review*.py tests/test_dispute_review.py tests/test_publish_permissions.py tests/test_publisher*.py tests/test_auth_api.py tests/test_auth_downloads.py tests/test_dispatch_export*.py tests/test_permissions.py
