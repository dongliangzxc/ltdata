#!/bin/bash
set -eu
cd "$(dirname "$0")/../.."
export QA_OUTPUT_DIR=$PWD/outputs/export-history-20261224/compatible
export PYTHONPATH=${QA_BCRYPT4:-"$HOME/.cache/uv/wheels-v7/pypi/bcrypt/4.0.1-cp36-abi3-macosx_10_10_universal2"}
backend/.venv/bin/python -c 'import bcrypt; print(bcrypt.__version__); assert bcrypt.__version__=="4.0.1"'
backend/.venv/bin/python docs/export-history-20261224/run-tests.py tests/test_export_history.py tests/test_export_api.py tests/test_export_completion.py tests/test_exporter.py tests/test_exporter_spec_aliases.py tests/test_camera_export_specs.py tests/test_auth_api.py tests/test_dispatch_export_permissions.py tests/test_dispatch_export_api.py tests/test_permissions.py tests/test_auth_downloads.py tests/test_upload_download_security.py
