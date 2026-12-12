"""Default URL mappings to the month before the processing month."""
from alembic import op
import sqlalchemy as sa

revision = "p91a1b2c3d4e5"
down_revision = "p89a1b2c3d4e5"
branch_labels = None
depends_on = None


def upgrade():
    if "enablement_auto" not in {col["name"] for col in sa.inspect(op.get_bind()).get_columns("item_url_mappings")}:
        op.add_column("item_url_mappings", sa.Column("enablement_auto", sa.SmallInteger(), nullable=False, server_default="1"))
    # Previously disabled links retain the user's explicit exclusion.
    op.execute(sa.text("UPDATE item_url_mappings SET enablement_auto = 0 WHERE is_enabled = 0"))


def downgrade():
    op.drop_column("item_url_mappings", "enablement_auto")
