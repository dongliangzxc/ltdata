"""Run inside the candidate API container, without exporting database settings."""
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from alembic import command
from alembic.config import Config

@event.listens_for(Engine, "connect")
def bound_wait(conn, record):
    with conn.cursor() as cursor:
        cursor.execute("SET SESSION lock_wait_timeout=10")
        cursor.execute("SET SESSION innodb_lock_wait_timeout=10")

from app.models.database import engine
from alembic.script import ScriptDirectory

config = Config("alembic.ini")
assert ScriptDirectory.from_config(config).get_heads() == ["sales_coeff_14_4"]
with engine.connect() as conn:
    assert conn.dialect.name == 'mysql'
    assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "p93a1b2c3d4e5"
    assert conn.execute(text("SELECT COLUMN_TYPE FROM information_schema.columns WHERE TABLE_SCHEMA=DATABASE() "
                             "AND TABLE_NAME='match_results' AND COLUMN_NAME='sales_coefficient'")).scalar_one() == "decimal(7,4)"
command.upgrade(config, "sales_coeff_14_4")
with engine.connect() as conn:
    assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "sales_coeff_14_4"
print("Migration complete")
