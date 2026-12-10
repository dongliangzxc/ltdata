"""FastMoss TikTok exports: period sales and original MYR price quotations."""
import re
from decimal import Decimal

MAPPING = {
    "商品名称": "item_name", "商品ID": "item_id", "商品图片": "item_image",
    "店铺名": "shop_name", "商品售价": "price", "国家/地区": "__ext__",
    "商品分类": "category_lv1", "佣金比例": "__ext__", "销量": "sales_qty",
    "销量环比": "__ext__", "总销量": "__ext__", "总销售额": "__ext__",
    "销售额": "sales_amount", "预估商品上架时间": "__ext__", "店铺总销量": "__ext__",
    "FastMoss 商品详情页": "__ext__", "TikTok 官网商品详情页": "item_url",
    "FastMoss 店铺详情页": "__ext__", "商品状态": "__ext__",
}
NAME = "海外-TK（FastMoss月榜）"
_NUMBER = r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,2})?"
_QUOTE = re.compile(rf"^(?:RM\s*)?({_NUMBER})(?:\s*[-~～—–至]\s*({_NUMBER}))?$", re.I)


def price_values(value):
    """Return a validated (low, high), without guessing a range midpoint."""
    match = _QUOTE.fullmatch(str(value if value is not None else "").strip())
    if not match:
        return None
    low = Decimal(match[1].replace(",", "")); high = Decimal(match[2].replace(",", "")) if match[2] else low
    return (low, high) if low <= high <= Decimal("9999999999.99") else None


def numeric_price(value):
    values = price_values(value)
    # Even an equal-endpoint quotation remains a source range.
    match = _QUOTE.fullmatch(str(value if value is not None else "").strip())
    return str(values[0]) if values and match[2] is None else None


def check_country(file_path, country_code):
    """A FastMoss country column must agree with the single selected country."""
    from app.services.excel_parser import iter_source_chunks
    seen = set()
    for frame in iter_source_chunks(file_path, preserve_values=True):
        if "国家/地区" not in frame.columns:
            return
        values = {str(value).strip().upper() for value in frame["国家/地区"].dropna() if str(value).strip()}
        if country_code and values - {country_code.upper()}:
            raise ValueError("TK文件的国家/地区与所选国家不一致；一个文件只能包含一个国家")
        seen.update(values)
        if len(seen) > 1:
            raise ValueError("TK文件包含多个国家，请拆分文件后上传")
