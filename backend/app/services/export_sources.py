"""Identify shared export jobs, including dispatch jobs created before source markers."""
from typing import Any


def is_dispatch_export_job(job: Any) -> bool:
    params = job.params if isinstance(job.params, dict) else {}
    source = params.get("export_source")
    if source is not None:
        return source == "dispatch"
    return bool(
        job.category_code or "months" in params or "allowed_category_codes" in params
        or (job.filename or "").startswith("分发结果_")
    )
