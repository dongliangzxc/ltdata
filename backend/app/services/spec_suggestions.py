"""Read-only, field-scoped suggestions; never infer a model's actual specs."""
import re
from sqlalchemy import case, func
from app.models.schemas import ModelRecord, ModelSpec
from app.services.model_review import EMPTY_VALUES, valid_spec_value


def spec_suggestions(db, model, definition, keyword, limit=20):
    keyword = keyword.strip().lower()
    if not keyword:
        return []
    if definition.spec_type in {'枚举型', 'enum'} and definition.spec_values:
        options = set(s.strip() for s in re.split(r'[,，;；\n]', definition.spec_values) if s.strip())
        return sorted((s for s in options if keyword in s.lower()),
                      key=lambda s: (0 if s.lower() == keyword else 1 if s.lower().startswith(keyword) else 2, s))[:limit]
    return _stored_values(db, definition, keyword, limit, model.brand_code)


def creation_spec_suggestions(db, definition, keyword, limit=20):
    """A new model has no id yet. Browse on focus and search across brands."""
    keyword = keyword.strip().lower()
    values = _stored_values(db, definition, keyword, limit)
    if definition.spec_type not in {'枚举型', 'enum'} or not definition.spec_values:
        return values

    # Offer configured choices even before first use. Keep historical values
    # selectable without changing the enum or the rules for completion.
    choices = [part.strip() for part in re.split(r'[,，;；\n]', definition.spec_values)]
    merged = {}
    for value in choices + values:
        if value and keyword in value.lower():
            merged.setdefault(value.casefold(), value)
    return sorted(merged.values(), key=lambda v: (
        v.lower() != keyword, not v.lower().startswith(keyword),
    ))[:limit]


def _stored_values(db, definition, keyword, limit, brand_code=None):
    value = func.trim(ModelSpec.spec_value)
    normalized = func.lower(value)
    escaped = keyword.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    # One grouped SQL statement, no per-model reads or full-library download.
    # Restrict the category and field in SQL before streaming valid results.
    grouped = db.query(func.min(value).label('value'), normalized.label('normalized'),
                       func.max(case((ModelRecord.brand_code == brand_code, 1), else_=0)).label('same_brand')) \
        .join(ModelRecord, ModelRecord.id == ModelSpec.model_id).filter(
        ModelRecord.category_code == definition.category_code, ModelRecord.status == 'active',
        ModelSpec.spec_name == definition.spec_name, func.length(value).between(1, 500),
        normalized.notin_(EMPTY_VALUES), normalized.like('%' + escaped + '%', escape='\\'),
    ).group_by(normalized).subquery()
    # Rank grouped columns in the outer query, including MySQL ONLY_FULL_GROUP_BY.
    rows = db.query(grouped.c.value).order_by(
        case((grouped.c.normalized == keyword, 0),
             (grouped.c.normalized.like(escaped + '%', escape='\\'), 1), else_=2),
        grouped.c.same_brand.desc(), grouped.c.normalized,
    ).yield_per(100)
    result, seen = [], set()
    for row in rows:
        candidate = row.value.strip()
        if candidate.casefold() in seen or candidate.lower() in EMPTY_VALUES:
            continue
        if definition.spec_type in {'枚举型', 'enum'} or valid_spec_value(definition, candidate):
            seen.add(candidate.casefold())
            result.append(candidate)
            if len(result) == limit:
                break
    return result
