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
    value = func.trim(ModelSpec.spec_value)
    normalized = func.lower(value)
    escaped = keyword.replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    # One grouped SQL statement, no per-model reads or full-library download.
    # Restrict the category and field in SQL before streaming valid results.
    grouped = db.query(func.min(value).label('value'), normalized.label('normalized'),
                       func.max(case((ModelRecord.brand_code == model.brand_code, 1), else_=0)).label('same_brand')) \
        .join(ModelRecord, ModelRecord.id == ModelSpec.model_id).filter(
        ModelRecord.category_code == model.category_code, ModelRecord.status == 'active',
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
        if candidate.casefold() not in seen and valid_spec_value(definition, candidate):
            seen.add(candidate.casefold())
            result.append(candidate)
            if len(result) == limit:
                break
    return result
