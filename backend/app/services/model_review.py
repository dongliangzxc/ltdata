"""Shared manual model selection and model-owned specification workflow."""
import hashlib
import json
import re
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException

from app.models.schemas import CleanJobRecord, MetadataSpec, ModelRecord, ModelSpec

MODEL_PENDING = "model_pending"
ATTRS_PENDING = "attrs_pending"
STAGED_STATUSES = (MODEL_PENDING, ATTRS_PENDING)
EMPTY_VALUES = {"", "-", "--", "未知", "待补", "n/a", "null", "none"}


def supports_model_review(category):
    return bool(category and category.strip())


def valid_spec_value(definition, value):
    value = str(value or "").strip()
    if value.lower() in EMPTY_VALUES:
        return False
    if definition.spec_type in {"数值型", "number", "numeric"}:
        try:
            number = Decimal(value)
            return number.is_finite() and (
                definition.decimal_places is None
                or max(0, -number.as_tuple().exponent) <= definition.decimal_places
            )
        except InvalidOperation:
            return False
    if definition.spec_type in {"枚举型", "enum"} and definition.spec_values:
        options = {part.strip() for part in re.split(r"[,，;；\n]", definition.spec_values) if part.strip()}
        values = [value] if definition.single_select else [part.strip() for part in re.split(r"[,，;；]", value)]
        return bool(values) and all(part in options for part in values)
    return True


def model_spec_states(db, models):
    """Bounded callers supply a model page; no per-model specification queries."""
    if not models:
        return {}
    categories = {m.category_code for m in models if supports_model_review(m.category_code)}
    if not categories:
        return {m.id: {"attribute_workflow": False, "attributes_complete": True, "missing_required_specs": []}
                for m in models}
    definitions = {}
    for spec in db.query(MetadataSpec).filter(MetadataSpec.category_code.in_(categories), MetadataSpec.required != 0).order_by(MetadataSpec.category_code, MetadataSpec.sort_order, MetadataSpec.spec_name, MetadataSpec.id):
        definitions.setdefault(spec.category_code, []).append(spec)
    values = {}
    required_model_ids = [m.id for m in models if definitions.get(m.category_code)]
    if required_model_ids:
        required_names = {spec.spec_name for specs in definitions.values() for spec in specs}
        for spec in db.query(ModelSpec).filter(ModelSpec.model_id.in_(required_model_ids), ModelSpec.spec_name.in_(required_names)):
            values.setdefault(spec.model_id, {})[spec.spec_name] = spec.spec_value
    result = {}
    for model in models:
        defs = definitions.get(model.category_code, [])
        missing = [d.spec_name for d in defs if d.required and not valid_spec_value(d, values.get(model.id, {}).get(d.spec_name))]
        result[model.id] = {
            "attribute_workflow": supports_model_review(model.category_code),
            "attributes_complete": not missing,
            "missing_required_specs": missing,
        }
    return result


def selection_status(db, model, clean_job_id, *, auto_confirm_complete=True):
    job = db.get(CleanJobRecord, clean_job_id)
    category = (job.category_code or job.dispatch_category_code) if job else None
    if not supports_model_review(category):
        return "confirmed"
    if model.category_code != category:
        raise HTTPException(422, "所选型号必须属于当前任务品类")
    if model.status != "active":
        raise HTTPException(422, "不能选用已停用的型号")
    if not auto_confirm_complete:
        return MODEL_PENDING
    return "confirmed" if model_spec_states(db, [model])[model.id]["attributes_complete"] else MODEL_PENDING


def spec_versions(db, models):
    """Compute the existing version format for one bounded page of models."""
    if not models:
        return {}
    specs = {}
    for mid, name, value in db.query(ModelSpec.model_id, ModelSpec.spec_name, ModelSpec.spec_value).filter(
            ModelSpec.model_id.in_([m.id for m in models])):
        specs.setdefault(mid, []).append((name, value or ""))
    definitions = {}
    for s in db.query(MetadataSpec).filter(
            MetadataSpec.category_code.in_({m.category_code for m in models})).order_by(MetadataSpec.id):
        definitions.setdefault(s.category_code, []).append(
            (s.id, s.spec_name, s.spec_type, s.spec_values, s.required, s.decimal_places, s.single_select))
    versions = {}
    for model in models:
        payload = [model.id, model.brand_code, model.category_code, model.series, model.model_code,
                   model.status, str(model.updated_at), sorted(specs.get(model.id, [])),
                   definitions.get(model.category_code, [])]
        versions[model.id] = hashlib.sha256(json.dumps(payload, ensure_ascii=False, default=str).encode()).hexdigest()
    return versions


def spec_version(db, model):
    """Detect concurrent edits to identity, field requirements and shared specs."""
    return spec_versions(db, [model])[model.id]


def row_version(mr, raw):
    content = [raw.id, raw.item_id, raw.item_name, raw.item_url, raw.platform, raw.month,
               raw.week_of_month, raw.brand_raw, str(raw.sales_qty), str(raw.price)]
    fingerprint = hashlib.sha256(json.dumps(content, ensure_ascii=False).encode()).hexdigest()
    return [mr.id, mr.model_id, mr.match_status, str(mr.updated_at), str(mr.reviewed_at), fingerprint]
