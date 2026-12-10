"""Exercise the exact migration against an old users table, then downgrade."""
import importlib.util
from pathlib import Path

from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import create_engine, inspect


def test_upgrade_defaults_deny_preserves_users_and_downgrades():
    migration = Path(__file__).parents[1] / "alembic/versions/p87a1b2c3d4e5_dispatch_export_permissions.py"
    spec = importlib.util.spec_from_file_location("dispatch_grants_migration", migration)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE users (id INTEGER PRIMARY KEY, username VARCHAR(100) NOT NULL)")
        connection.exec_driver_sql("INSERT INTO users VALUES (1, 'existing')")
        with Operations.context(MigrationContext.configure(connection)):
            module.upgrade()
            assert connection.exec_driver_sql("SELECT username, dispatch_export_categories FROM users").one() == ("existing", None)
            module.downgrade()
        assert [c["name"] for c in inspect(connection).get_columns("users")] == ["id", "username"]
        assert connection.exec_driver_sql("SELECT username FROM users").scalar_one() == "existing"
