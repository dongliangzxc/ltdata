"""Remember who downloaded each finished product export."""
from alembic import op
import sqlalchemy as sa

revision = "export_downloads_20261224"
down_revision = "sales_coeff_14_4"
branch_labels = None
depends_on = None


def upgrade():
    # The app may already have initialized the new table with create_all.
    if not op.get_context().as_sql and sa.inspect(op.get_bind()).has_table("export_downloads"):
        return
    op.create_table(
        "export_downloads",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("job_id", sa.Integer(), sa.ForeignKey("export_jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("username", sa.String(100), nullable=False),
        sa.Column("display_name", sa.String(100), nullable=False),
        sa.Column("downloaded_at", sa.DateTime(), nullable=False),
        sa.UniqueConstraint("job_id", "user_id", name="uq_export_download_user"),
    )


def downgrade():
    op.drop_table("export_downloads")
