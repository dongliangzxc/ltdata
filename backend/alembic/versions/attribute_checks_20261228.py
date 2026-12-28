"""Category checks and task-local model specification changes."""
from alembic import op
import sqlalchemy as sa

revision = "attribute_checks_20261228"
down_revision = "export_downloads_20261224"
branch_labels = depends_on = None


def upgrade():
    inspector = None if op.get_context().as_sql else sa.inspect(op.get_bind())
    if not inspector or not inspector.has_table("attribute_checks"):
        _create_checks()
    columns = {c["name"] for c in inspector.get_columns("match_results")} if inspector else set()
    for name in ("task_specs", "prev_task_specs"):
        if name not in columns:
            op.add_column("match_results", sa.Column(name, sa.JSON, nullable=True))
    if not inspector or "idx_match_reuse" not in {idx["name"] for idx in inspector.get_indexes("match_results")}:
        op.create_index("idx_match_reuse", "match_results", ["match_source", "match_status", "raw_data_id"])


def _create_checks():
    op.create_table(
        "attribute_checks",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("category_code", sa.String(100), nullable=False, index=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("condition_field", sa.String(200), nullable=False),
        sa.Column("condition_value", sa.String(500), nullable=False),
        sa.Column("requirements", sa.JSON, nullable=False),
        sa.Column("enabled", sa.Boolean, nullable=False),
        sa.Column("version", sa.Integer, nullable=False),
        sa.UniqueConstraint("category_code", "name", name="uq_attribute_check_name"),
    )


def downgrade():
    op.drop_index("idx_match_reuse", table_name="match_results")
    for name in ("task_specs", "prev_task_specs"):
        op.drop_column("match_results", name)
    op.drop_table("attribute_checks")
