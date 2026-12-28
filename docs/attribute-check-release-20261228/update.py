"""Run a bounded, additive upgrade on the existing database."""
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from alembic import command
from alembic.config import Config

@event.listens_for(Engine,"connect")
def set_limits(conn,_):
    with conn.cursor() as cursor:
        cursor.execute("SET SESSION lock_wait_timeout=10")

command.upgrade(Config("alembic.ini"), "attribute_checks_20261228")
