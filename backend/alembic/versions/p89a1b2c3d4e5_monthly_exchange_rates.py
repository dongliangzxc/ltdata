"""Monthly platform/country FX; preserve legacy country rates and original amounts."""
from alembic import op
import sqlalchemy as sa

revision = 'p89a1b2c3d4e5'
down_revision = 'p88a1b2c3d4e5'
branch_labels = None
depends_on = None


def upgrade():
    if 'monthly_exchange_rates' not in sa.inspect(op.get_bind()).get_table_names():
        op.create_table(
            'monthly_exchange_rates',
            sa.Column('id', sa.Integer(), primary_key=True),
            sa.Column('platform', sa.String(50), nullable=False),
            sa.Column('country_code', sa.String(8), nullable=False),
            sa.Column('month', sa.Integer(), nullable=False),
            sa.Column('currency_code', sa.String(8), nullable=False),
            sa.Column('rate_to_usd', sa.Numeric(18, 8), nullable=False),
            sa.Column('rate_to_cny', sa.Numeric(18, 8), nullable=False),
            sa.Column('operator', sa.String(100)),
            sa.Column('created_at', sa.DateTime()),
            sa.Column('updated_at', sa.DateTime()),
            sa.UniqueConstraint('platform', 'country_code', 'month', name='uq_monthly_fx_platform_country_month'),
        )
    if 'ix_monthly_fx_lookup' not in {index['name'] for index in sa.inspect(op.get_bind()).get_indexes('monthly_exchange_rates')}:
        op.create_index('ix_monthly_fx_lookup', 'monthly_exchange_rates', ['platform', 'country_code', 'month'])


def downgrade():
    op.drop_index('ix_monthly_fx_lookup', table_name='monthly_exchange_rates')
    op.drop_table('monthly_exchange_rates')
