"""Live checks of model specifications, including item-level monthly corrections."""
from collections import defaultdict
from typing import Annotated

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from sqlalchemy import and_, false, or_

from app.models.schemas import AttributeCheck, MatchResult, MetadataSpec, ModelRecord, ModelSpec
from app.services.exporter import SPEC_NAME_ALIASES
from app.services.model_review import valid_spec_value

CHECKABLE = ("pending", "text_only", "matched", "url_matched", "confirmed",
             "ai_confirmed", "model_pending", "attrs_pending")
Value = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
FieldName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class RuleInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    condition_field: FieldName
    condition_value: Value
    requirements: dict[FieldName, Value] = Field(min_length=1, max_length=100)
    enabled: bool = True
    version: int | None = None


class TaskEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model_id: int = Field(gt=0)
    version: str
    specs: dict[str, Annotated[str, StringConstraints(max_length=500)]]


def definitions(db, category):
    return {d.spec_name: d for d in db.query(MetadataSpec).filter_by(category_code=category)
            .order_by(MetadataSpec.sort_order, MetadataSpec.id)}


def validate_fields(fields, values, *, rule=False):
    for name, value in values.items():
        if name not in fields:
            raise HTTPException(422, f"当前品类未定义属性「{name}」")
        if value and not valid_spec_value(fields[name], value):
            # Rules may also check a literal placeholder in an existing text field.
            if rule and fields[name].spec_type not in ("数值型", "number", "numeric", "枚举型", "enum"):
                continue
            raise HTTPException(422, f"属性「{name}」的值不符合字段要求")


def active_rules(db, category):
    if not category:
        return []
    return db.query(AttributeCheck).filter_by(category_code=category, enabled=True).order_by(AttributeCheck.id).all()


def current_specs(category, specs):
    """Use the same historical field names as the task spreadsheet, without filling explicit blanks."""
    values = dict(specs)
    for current, old in SPEC_NAME_ALIASES.get(category, {}).items():
        if old in specs:
            values.setdefault(current, specs[old])
    return values


def errors_for(rules, specs):
    errors = []
    for rule in rules:
        if (specs.get(rule.condition_field) or "").strip() != rule.condition_value:
            continue
        for name, expected in rule.requirements.items():
            actual = (specs.get(name) or "").strip()
            if actual != expected:
                errors.append(dict(rule=rule.name, condition=f"{rule.condition_field} = {rule.condition_value}",
                                   field=name, expected=expected, actual=actual))
    return errors


def check_filter(db, job):
    """Evaluate shared values once per model. Only manually overridden items need individual checks."""
    category = job.category_code or job.dispatch_category_code
    rules = active_rules(db, category)
    if not rules:
        return false()
    scope = (MatchResult.clean_job_id == job.id, MatchResult.match_status.in_(CHECKABLE))
    models = (db.query(MatchResult.model_id).join(ModelRecord, ModelRecord.id == MatchResult.model_id)
              .filter(*scope, ModelRecord.category_code == category).distinct())
    names = {name for r in rules for name in (r.condition_field, *r.requirements)}
    names.update(old for current, old in SPEC_NAME_ALIASES.get(category, {}).items() if current in names)
    specs = defaultdict(dict)
    for mid, name, value in db.query(ModelSpec.model_id, ModelSpec.spec_name, ModelSpec.spec_value).filter(
            ModelSpec.model_id.in_(models), ModelSpec.spec_name.in_(names)).order_by(ModelSpec.id):
        specs[mid][name] = value
    for mid, values in specs.items():
        specs[mid] = current_specs(category, values)
    failed = [mid for mid, values in specs.items() if errors_for(rules, values)]
    individual = [rid for rid, mid, changes in db.query(MatchResult.id, MatchResult.model_id, MatchResult.task_specs)
                  .filter(*scope, MatchResult.task_specs.isnot(None), MatchResult.model_id.in_(models))
                  if errors_for(rules, {**specs[mid], **changes})]
    return and_(*scope, or_(and_(MatchResult.task_specs.is_(None), MatchResult.model_id.in_(failed)),
                            MatchResult.id.in_(individual)))
