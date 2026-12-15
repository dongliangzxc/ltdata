"""Widen weekly period keys for January-1 year weeks; retain every stored value."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.engine import make_url
from app.core.config import settings

revision = 'p93a1b2c3d4e5'
down_revision = 'p92a1b2c3d4e5'
branch_labels = None
depends_on = None


def _tables():
    schema = make_url(settings.ANALYTICS_DATABASE_URL).database if op.get_bind().dialect.name == 'mysql' else None
    tables = [(name, None) for name in ('raw_data', 'cleaned_data', 'clean_jobs')]
    if sa.inspect(op.get_bind()).has_table('published_items', schema=schema):
        tables.append(('published_items', schema))
    return tables


def upgrade():
    bind = op.get_bind()
    if bind.dialect.name == 'mysql':
        # Fail promptly on busy metadata locks rather than queue behind user tasks.
        bind.exec_driver_sql('SET SESSION lock_wait_timeout = 10')
        bind.exec_driver_sql('SET SESSION innodb_lock_wait_timeout = 10')
    for table, schema in _tables():
        column = next(c for c in sa.inspect(bind).get_columns(table, schema=schema) if c['name'] == 'week_of_month')
        if isinstance(column['type'], sa.SmallInteger):
            print(f'Widening {table}.week_of_month to INT', flush=True)
            with op.batch_alter_table(table, schema=schema) as batch:
                batch.alter_column('week_of_month', existing_type=column['type'], type_=sa.Integer(), existing_nullable=False, existing_server_default='0')
            print(f'Widened {table}.week_of_month', flush=True)


def downgrade():
    # Validate all tables before any narrowing; annual keys must never be truncated.
    for name, schema in _tables():
        table = sa.Table(name, sa.MetaData(), schema=schema, autoload_with=op.get_bind())
        if op.get_bind().execute(sa.select(table.c.week_of_month).where(table.c.week_of_month > 5).limit(1)).first():
            raise RuntimeError('已有年周数据，禁止缩小周期字段；请先制定数据回退方案')
    for name, schema in _tables():
        with op.batch_alter_table(name, schema=schema) as batch:
            batch.alter_column('week_of_month', existing_type=sa.Integer(), type_=sa.SmallInteger(), existing_nullable=False, existing_server_default='0')
