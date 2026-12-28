"""Add private monthly report templates and short-lived generation results."""
from alembic import op
import sqlalchemy as sa

revision = "monthly_reports_20261228"
down_revision = "attribute_checks_20261228"
branch_labels = depends_on = None


def upgrade():
    inspector = None if op.get_context().as_sql else sa.inspect(op.get_bind())
    if not inspector or not inspector.has_table("monthly_templates"):
        op.create_table(
            "monthly_templates",
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("owner_id", sa.Integer, nullable=False),
            sa.Column("category_code", sa.String(50), nullable=False),
            sa.Column("name", sa.String(80), nullable=False),
            sa.Column("version", sa.Integer, nullable=False),
            sa.Column("design", sa.JSON, nullable=False),
            sa.UniqueConstraint("owner_id", "category_code", "name", name="uq_monthly_template"),
            sqlite_autoincrement=True,
        )
    if not inspector or not inspector.has_table("monthly_runs"):
        op.create_table(
            "monthly_runs",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("owner_id", sa.Integer, nullable=False),
            sa.Column("category_code", sa.String(50), nullable=False),
            sa.Column("created_at", sa.DateTime, nullable=False, index=True),
            sa.Column("status", sa.String(16), nullable=False),
            sa.Column("result", sa.JSON, nullable=True),
            sa.Column("error", sa.String(300), nullable=True),
        )


def downgrade():
    op.drop_table("monthly_runs")
    op.drop_table("monthly_templates")
