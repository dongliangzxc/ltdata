"""Reproduce collection/order through the unrelated full-suite-only clean retry failure."""
import json
from pathlib import Path
import runpy
import sys
from fastapi.testclient import TestClient
import pytest
import traceback
import fastapi.applications

original_handler = fastapi.applications.http_exception_handler
async def audited_handler(request, exc):
    if "/tasks/upsert-monthly" in request.url.path and getattr(exc, "status_code", 0) == 500:
        print("CLEAN_EXCEPTION_CHAIN", "".join(traceback.format_exception(exc)), flush=True)
    return await original_handler(request, exc)
fastapi.applications.http_exception_handler = audited_handler

original_post = TestClient.post
def audited_post(self, *args, **kwargs):
    response = original_post(self, *args, **kwargs)
    if args and "/tasks/upsert-monthly" in str(args[0]) and response.status_code == 500:
        print("CLEAN_500_BODY", response.text, flush=True)
    return response
TestClient.post = audited_post

class ThroughRetry:
    def pytest_collection_modifyitems(self, session, config, items):
        index = next(i for i, item in enumerate(items) if item.name == "test_upsert_monthly_clean_task_rolls_back_failed_rerun_and_allows_retry")
        del items[index + 1:]

original_main = pytest.main
pytest.main = lambda args: original_main(args, plugins=[ThroughRetry()])
runpy.run_path(str(Path(__file__).with_name("run-tests.py")), run_name="__main__")
