"""Overseas sales header rules; currency labels never convert data values."""
from collections import Counter

MAPPINGS = {
    "shopee": ("海外-虾皮", {
        "产品id": "item_id", "商品名": "item_name", "商品图片": "item_image",
        "链接": "item_url", "品牌名": "brand_raw", "价格": "price",
        "月销量": "sales_qty", "月销售额": "sales_amount",
    }),
    "amazon": ("海外-亚马逊", {
        "ASIN": "item_id", "产品名称": "item_name", "主图": "item_image",
        "URL": "item_url", "品牌": "brand_raw", "实际价格": "price",
        "Listing月销量": "sales_qty", "Listing月销额": "sales_amount",
    }),
}


def header_key(column: str) -> str:
    """Match overseas monetary keywords regardless of prefix or currency unit.

    Sales amount takes priority if a header also mentions price. Other fields
    retain exact matching; cell values and stored templates are never changed.
    """
    name = column.strip()
    if "销售额" in name or "销额" in name:
        return "销售额"
    if "价格" in name:
        return "价格"
    return name


def adapt_mapping(columns: list[str], mapping: dict, platform: str | None) -> dict:
    if platform not in MAPPINGS:
        return mapping
    # Multiple source columns for a standard field require explicit review.
    keys = [header_key(column) for column in columns]
    counts = Counter(keys)
    template_keys = Counter(header_key(column) for column in mapping)
    normalized = {header_key(column): target for column, target in mapping.items()}
    result = {}
    for column, key in zip(columns, keys):
        if counts[key] > 1 or template_keys[key] > 1:
            result[column] = "__ext__"
        else:
            result[column] = mapping.get(column, normalized.get(key, "__ext__"))
    return result
