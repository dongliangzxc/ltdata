"""Isolate published items by market without assigning a guessed country to legacy rows."""
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.models.analytics_db import analytics_engine

revision = "market_scope_20261231"
down_revision = "monthly_reports_20261228"
branch_labels = depends_on = None
KEY = ["platform", "item_id", "month", "week_of_month"]
TABLE = "published_items"


def upgrade():
    with analytics_engine.begin() as conn:
        inspect = sa.inspect(conn)
        if not inspect.has_table(TABLE):
            return
        op = Operations(MigrationContext.configure(conn))
        keys = {x["name"]: x["column_names"] for x in inspect.get_unique_constraints(TABLE)}
        if keys.get("uq_published_item") == ["country_code", *KEY]:
            return
        if keys.get("uq_published_item") not in (None, KEY):
            raise RuntimeError("分析库发布唯一键与预期不符，请先核对")
        if any(cols == KEY and name != "uq_published_item" for name, cols in keys.items()):
            raise RuntimeError("存在其他旧发布唯一键，请先核对")
        if "country_code" not in {c["name"] for c in inspect.get_columns(TABLE)}:
            op.add_column(TABLE, sa.Column("country_code", sa.String(8), nullable=False, server_default=""))
        with op.batch_alter_table(TABLE) as batch:
            if "uq_published_item" in keys:
                batch.drop_constraint("uq_published_item", type_="unique")
            batch.create_unique_constraint("uq_published_item", ["country_code", *KEY])


def downgrade():
    with analytics_engine.begin() as conn:
        if not sa.inspect(conn).has_table(TABLE):
            return
        if conn.execute(sa.text("SELECT 1 FROM published_items WHERE country_code <> '' LIMIT 1")).first():
            raise RuntimeError("已有分市场的发布数据，禁止降级丢失国家信息")
        with Operations(MigrationContext.configure(conn)).batch_alter_table(TABLE) as batch:
            batch.drop_constraint("uq_published_item", type_="unique")
            batch.create_unique_constraint("uq_published_item", KEY)
            batch.drop_column("country_code")
