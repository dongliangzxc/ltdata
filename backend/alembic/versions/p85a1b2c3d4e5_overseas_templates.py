"""Seed overseas sales templates without replacing existing user rules."""
import hashlib
import sqlalchemy as sa
from alembic import op

revision = "p85a1b2c3d4e5"
down_revision = "p84a1b2c3d4e5"
branch_labels = None
depends_on = None

# Keep migration inputs stable when application rules evolve.
TEMPLATES = [
    ("海外-虾皮", "shopee", {"产品id": "item_id", "商品名": "item_name", "商品图片": "item_image", "链接": "item_url", "品牌名": "brand_raw", "价格": "price", "月销量": "sales_qty", "月销售额": "sales_amount"}),
    ("海外-亚马逊", "amazon", {"ASIN": "item_id", "产品名称": "item_name", "主图": "item_image", "URL": "item_url", "品牌": "brand_raw", "实际价格": "price", "Listing月销量": "sales_qty", "Listing月销额": "sales_amount"}),
]


def upgrade():
    connection = op.get_bind()
    table = sa.Table("column_templates", sa.MetaData(), autoload_with=connection)
    for name, platform, mapping in TEMPLATES:
        if not connection.execute(sa.select(table.c.id).where(table.c.module == "sales", table.c.name == name)).first():
            connection.execute(table.insert().values(
                name=name, module="sales", platform=platform, mapping=mapping,
                col_fingerprint=hashlib.md5(",".join(sorted(mapping)).encode()).hexdigest(),
                ignore_columns=[], is_builtin=1,
            ))


def downgrade():
    # Retain rules and upload references on rollback; they are compatible data.
    pass
