"""Read-only data quality warnings for the upload confirmation UI."""
from pathlib import Path

import pandas as pd

from app.services.excel_parser import iter_source_chunks, upload_numeric_values
from app.services.kuaishou import is_kuaishou_mapping
from app.services.price_values import price_range
from app.services.tiktok import price_values as tiktok_price_values
from app.utils.url_utils import extract_item_id


FIELD_LABELS = {
    "item_id": "商品 ID", "item_name": "商品名称", "platform": "平台",
    "month": "月份", "sales_qty": "销量", "sales_amount": "销售额",
    "price": "价格", "ref_price": "参考价格",
}
REQUIRED_FIELDS = set(FIELD_LABELS) - {"ref_price"}
MAX_WARNING_SAMPLES = 50


def inspect_upload_values(
    file_path: str | Path,
    mapping: dict,
    ignore_columns: list,
    *,
    filename_month: int | None = None,
    filename_platform: str | None = None,
    selected_weeks: list | None = None,
) -> dict:
    """Scan all rows in bounded chunks; return counts and at most 50 examples.

    Warnings are informational. This never creates jobs, changes source files,
    or rejects a record because of a data quality issue.
    """
    result = {
        "total_rows": 0, "affected_rows": 0, "issue_count": 0,
        "counts": {"missing_required": 0, "invalid_number": 0, "invalid_month": 0},
        "samples": [], "truncated": False,
    }
    ignored = set(ignore_columns)
    kuaishou = filename_platform == "kuaishou" and is_kuaishou_mapping({k: v for k, v in mapping.items() if k not in ignored})
    from app.services.data_period import normalize_week, normalize_week_selection, source_month
    from app.services.excel_parser import _clean
    selected = normalize_week_selection(selected_weeks)
    week_column = next((column for column, target in mapping.items() if target == "week" and column not in ignored), None)
    if selected and week_column is None:
        raise ValueError("筛选周次需要映射文件中的周次列")
    for frame in iter_source_chunks(file_path, preserve_values=True):
        if selected:
            frame = frame.loc[frame[week_column].map(lambda value: normalize_week(_clean(value), required=True) in selected)]
            if frame.empty:
                continue
        result["total_rows"] += len(frame)
        affected = pd.Series(False, index=frame.index)
        candidates = []
        sources = {}
        for column in frame.columns:
            target = mapping.get(column)
            if column not in ignored and target in FIELD_LABELS:
                sources.setdefault(target, column)

        def add_warning(mask: pd.Series, code: str, field: str, column, values: pd.Series, message: str):
            nonlocal affected
            count = int(mask.sum())
            if not count:
                return
            affected |= mask
            result["issue_count"] += count
            result["counts"][code] += count
            if len(result["samples"]) >= MAX_WARNING_SAMPLES:
                return
            for row_number in frame.index[mask][:MAX_WARNING_SAMPLES]:
                value = values.loc[row_number]
                candidates.append({
                    "row": int(row_number), "field": field, "column": column,
                    "value": None if pd.isna(value) else str(value)[:200],
                    "message": message,
                })

        for field, label in FIELD_LABELS.items():
            # The importer fills these from the filename before inserting.
            if (field == "month" and filename_month is not None) or (field == "platform" and filename_platform):
                continue
            column = sources.get(field)
            values = frame[column] if column is not None else pd.Series(None, index=frame.index, dtype=object)
            if kuaishou and field == "item_id":
                column = next((c for c, target in mapping.items() if target == "item_url" and c not in ignored), None)
                values = frame[column].map(lambda v: (extract_item_id(str(v)) or (None, None))[1])
            if field == "month" and week_column is not None:
                values = pd.Series([source_month(_clean(m), _clean(w)) for m, w in zip(values, frame[week_column])], index=frame.index)
            missing = values.isna() | values.fillna("").astype(str).str.strip().eq("")
            if field in REQUIRED_FIELDS:
                add_warning(missing, "missing_required", field, column, values, f"{label}为空")
            if field in {"sales_qty", "sales_amount", "price", "ref_price", "month"}:
                numbers = upload_numeric_values(values, field)
                if field == "month":
                    valid = numbers.between(100001, 999912) & numbers.mod(100).between(1, 12)
                    add_warning(~missing & ~valid, "invalid_month", field, column, values, "月份无效，应为 YYYYMM，如 202610")
                else:
                    description = "销量应为整数，且不能超出可保存范围" if field == "sales_qty" else f"{label}格式无效或超出可保存范围"
                    valid = numbers.notna()
                    if filename_platform == "tiktok" and field == "price" and column == "商品售价":
                        valid = values.map(lambda v: tiktok_price_values(v) is not None)
                    if kuaishou and field == "price":
                        valid |= values.map(lambda v: price_range(v) is not None)
                    add_warning(~missing & ~valid, "invalid_number", field, column, values, description)
        result["affected_rows"] += int(affected.sum())
        candidates.sort(key=lambda sample: (sample["row"], sample["field"]))
        result["samples"].extend(candidates[:MAX_WARNING_SAMPLES - len(result["samples"])])
    result["truncated"] = result["issue_count"] > len(result["samples"])
    return result
