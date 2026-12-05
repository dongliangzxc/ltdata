"""Persist model-review export snapshots; existing results keep their states."""
from alembic import op
import sqlalchemy as sa

revision = "p83a1b2c3d4e5"
down_revision = "p82a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    if "model_review_batches" not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            "model_review_batches",
            sa.Column("id", sa.String(32), primary_key=True),
            sa.Column("clean_job_id", sa.Integer(), nullable=False, index=True),
            sa.Column("operator", sa.String(100), nullable=False),
            sa.Column("snapshot", sa.JSON(), nullable=False),
            sa.Column("created_at", sa.DateTime(), nullable=False),
        )


def downgrade():
    op.drop_table("model_review_batches")
