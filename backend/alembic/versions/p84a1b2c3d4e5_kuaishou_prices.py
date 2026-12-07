"""Add original product prices without changing existing numeric columns."""
import sqlalchemy as sa
import hashlib
from alembic import op
from app.models.analytics_db import analytics_engine

revision = "p84a1b2c3d4e5"
down_revision = "p83a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    if "price_raw" not in {c["name"] for c in sa.inspect(op.get_bind()).get_columns("raw_data")}:
        op.add_column("raw_data", sa.Column("price_raw", sa.Text(), nullable=True))
    if sa.inspect(op.get_bind()).has_table("column_templates"):
        from app.services.kuaishou import MAPPING
        table = sa.Table("column_templates", sa.MetaData(), autoload_with=op.get_bind())
        if not op.get_bind().execute(sa.select(table.c.id).where(table.c.name == "快手飞瓜月榜", table.c.module == "sales")).first():
            op.get_bind().execute(table.insert().values(
                name="快手飞瓜月榜", module="sales", platform="kuaishou", mapping=MAPPING,
                col_fingerprint=hashlib.md5(",".join(sorted(MAPPING)).encode()).hexdigest(),
                ignore_columns=[], is_builtin=1,
            ))
    # Analytics may be a separate database (also true for isolated SQLite QA).
    with analytics_engine.begin() as connection:
        inspector = sa.inspect(connection)
        if inspector.has_table("published_items") and "price_raw" not in {c["name"] for c in inspector.get_columns("published_items")}:
            connection.exec_driver_sql("ALTER TABLE published_items ADD COLUMN price_raw TEXT NULL")


def downgrade():
    # Do not silently discard uploaded/published originals during rollback.
    if op.get_bind().execute(sa.text("SELECT 1 FROM raw_data WHERE price_raw IS NOT NULL LIMIT 1")).first():
        raise RuntimeError("已有价格原文，降级前须备份并明确处理原始价格")
    with analytics_engine.begin() as connection:
        if sa.inspect(connection).has_table("published_items"):
            if connection.execute(sa.text("SELECT 1 FROM published_items WHERE price_raw IS NOT NULL LIMIT 1")).first():
                raise RuntimeError("分析库已有价格原文，禁止直接降级丢失数据")
            connection.exec_driver_sql("ALTER TABLE published_items DROP COLUMN price_raw")
    op.drop_column("raw_data", "price_raw")
