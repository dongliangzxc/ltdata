"""Add the TikTok FastMoss sales template, preserving existing rules."""
import hashlib
import sqlalchemy as sa
from alembic import op

revision = "p86a1b2c3d4e5"
down_revision = "p85a1b2c3d4e5"
branch_labels = None
depends_on = None

MAPPING = {
    "商品名称": "item_name", "商品ID": "item_id", "商品图片": "item_image",
    "店铺名": "shop_name", "商品售价": "price", "国家/地区": "__ext__",
    "商品分类": "category_lv1", "佣金比例": "__ext__", "销量": "sales_qty",
    "销量环比": "__ext__", "总销量": "__ext__", "总销售额": "__ext__",
    "销售额": "sales_amount", "预估商品上架时间": "__ext__", "店铺总销量": "__ext__",
    "FastMoss 商品详情页": "__ext__", "TikTok 官网商品详情页": "item_url",
    "FastMoss 店铺详情页": "__ext__", "商品状态": "__ext__",
}


def upgrade():
    connection = op.get_bind()
    table = sa.Table("column_templates", sa.MetaData(), autoload_with=connection)
    if not connection.execute(sa.select(table.c.id).where(table.c.module == "sales", table.c.name == "海外-TK（FastMoss月榜）")).first():
        connection.execute(table.insert().values(
            name="海外-TK（FastMoss月榜）", module="sales", platform="tiktok", mapping=MAPPING,
            col_fingerprint=hashlib.md5(",".join(sorted(MAPPING)).encode()).hexdigest(),
            ignore_columns=[], is_builtin=1,
        ))


def downgrade():
    # Rules and historical upload references are backward-compatible data.
    pass
