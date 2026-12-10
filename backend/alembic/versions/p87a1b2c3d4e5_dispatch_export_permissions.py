"""Grant dispatch result downloads per user and category (default deny)."""
import sqlalchemy as sa
from alembic import op

revision = "p87a1b2c3d4e5"
down_revision = "p86a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("dispatch_export_categories", sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_column("dispatch_export_categories")
