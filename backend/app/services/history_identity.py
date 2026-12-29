"""历史文件中的型号占位写法，不适用于品牌、系列或商品标题。"""


def is_pending_model_value(value: str | None) -> bool:
    text = (value or "").strip()
    return text in {"无", "待补", "待补型号"} or text.startswith("待补型号-")
