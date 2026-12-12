"""Store independent specification ordering for each category."""
import sqlalchemy as sa
from alembic import op

revision = "p88a1b2c3d4e5"
down_revision = "p87a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("metadata_specs") as batch:
        batch.add_column(sa.Column("sort_order", sa.Integer(), nullable=False, server_default="0"))


def downgrade():
    with op.batch_alter_table("metadata_specs") as batch:
        batch.drop_column("sort_order")
