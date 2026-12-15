"""Sales quantity conditions for cleaning intervention rules (original period sales)."""
from decimal import Decimal, InvalidOperation

MAX_SALES_QTY = 2147483647
SALES_OPS = {"eq", "gt", "gte", "lt", "lte", "between"}


def _quantity(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        raise ValueError("销量必须是 0~2147483647 的整数")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError("销量必须是 0~2147483647 的整数") from None
    if not number.is_finite() or number < 0 or number > MAX_SALES_QTY or number != number.to_integral_value():
        raise ValueError("销量必须是 0~2147483647 的整数")
    return int(number)


def validate_sales_condition(condition: object) -> dict:
    if not isinstance(condition, dict):
        raise ValueError("sales_qty 必须是对象")
    op = condition.get("op")
    if not isinstance(op, str) or op not in SALES_OPS:
        raise ValueError("销量关系必须是 eq/gt/gte/lt/lte/between")
    if op == "between":
        lower, upper = _quantity(condition.get("min")), _quantity(condition.get("max"))
        if lower > upper:
            raise ValueError("销量区间下限不能大于上限")
        return {"op": op, "min": lower, "max": upper}
    return {"op": op, "value": _quantity(condition.get("value"))}


def matches_sales_condition(value: int | None, condition: dict | None) -> bool:
    # Missing values are distinct from a real zero; never default them to zero.
    if value is None or condition is None:
        return False
    op = condition["op"]
    if op == "between":
        return condition["min"] <= value <= condition["max"]
    target = condition["value"]
    return {"eq": value == target, "gt": value > target, "gte": value >= target,
            "lt": value < target, "lte": value <= target}[op]


def sales_condition_summary(condition: object) -> str:
    try:
        valid = validate_sales_condition(condition)
    except ValueError:
        return "销量条件无效（不命中）"
    if valid["op"] == "between":
        return f"销量 {valid['min']} - {valid['max']}（含边界）"
    label = {"eq": "=", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}[valid["op"]]
    return f"销量 {label} {valid['value']}"
