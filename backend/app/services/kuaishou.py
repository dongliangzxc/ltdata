"""Feigua file adapter; shared upload and downstream workflows stay in charge."""
MAPPING = {
    "商品名称": "item_name", "商品价格": "price", "预估直播销量": "sales_qty",
    "预估直播销售额": "sales_amount", "商品链接": "item_url",
    "商品图片链接": "item_image", "品牌": "brand_raw", "店铺名称": "shop_name",
    "排名": "__ext__", "商品来源": "__ext__", "商品品类": "__ext__",
    "关联播主": "__ext__", "关联直播": "__ext__", "店铺自播销量": "__ext__",
    "店铺自播销售额": "__ext__", "达人分销销量": "__ext__", "达人分销销售额": "__ext__",
    "飞瓜商品详情页链接": "__ext__", "首推时间": "__ext__",
}


def is_kuaishou_mapping(mapping):
    return all(mapping.get(column) == MAPPING[column] for column in
               ("商品价格", "预估直播销量", "预估直播销售额", "商品链接"))


def is_kuaishou_columns(columns):
    return {key for key, value in MAPPING.items() if value != "__ext__"}.issubset(columns)
