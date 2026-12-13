"""Keep independent URL mappings per confirmation month, including NULL dates."""
from alembic import op
import sqlalchemy as sa

revision = "p92a1b2c3d4e5"
down_revision = "p91a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    # The generated non-NULL key also enforces uniqueness for undated rows,
    # which a nullable four-column UNIQUE cannot do on MySQL or SQLite.
    bind=op.get_bind()
    if op.get_context().as_sql:
        columns,unique=set(),{"uq_platform_item"}
    else:
        inspector=sa.inspect(bind)
        columns={c["name"] for c in inspector.get_columns("item_url_mappings")}
        unique={c["name"] for c in inspector.get_unique_constraints("item_url_mappings")}
    if "data_period" in columns and "uq_platform_item_period" in unique and "uq_platform_item" not in unique:
        return
    with op.batch_alter_table("item_url_mappings") as batch:
        if "data_period" not in columns:
            batch.add_column(sa.Column("data_period", sa.Integer(), sa.Computed(
            "coalesce(data_year, 0) * 100 + coalesce(data_month, 0)", persisted=False)))
        if "uq_platform_item_period" not in unique:
            batch.create_unique_constraint("uq_platform_item_period", ["platform", "item_id", "data_period"])
        if "uq_platform_item" in unique:
            batch.drop_constraint("uq_platform_item", type_="unique")


def downgrade():
    # Never silently discard monthly history to make the old unique key fit.
    duplicate = op.get_bind().execute(sa.text(
        "SELECT 1 FROM item_url_mappings GROUP BY platform,item_id HAVING COUNT(*)>1 LIMIT 1"
    )).first()
    if duplicate:
        raise RuntimeError("存在同一链接的多个月份版本，禁止降级以免丢失历史映射")
    with op.batch_alter_table("item_url_mappings") as batch:
        batch.drop_constraint("uq_platform_item_period", type_="unique")
        batch.drop_column("data_period")
        batch.create_unique_constraint("uq_platform_item", ["platform", "item_id"])
