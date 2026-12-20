"""The coefficient precision migration preserves existing values on SQLite/MySQL paths."""
import runpy
from decimal import Decimal
from pathlib import Path

import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations


MIGRATION = Path(__file__).parents[1] / "alembic" / "versions" / "sales_coeff_14_4_expand_sales_coefficient.py"


def test_sales_coefficient_migration_widens_and_downgrades_type_without_data_loss():
    migration = runpy.run_path(str(MIGRATION))
    engine = sa.create_engine("sqlite:///:memory:")
    with engine.begin() as connection:
        metadata = sa.MetaData()
        table = sa.Table(
            "match_results",
            metadata,
            sa.Column("id", sa.Integer, primary_key=True),
            sa.Column("sales_coefficient", sa.Numeric(7, 4), nullable=True),
        )
        metadata.create_all(connection)
        connection.execute(table.insert().values(id=1, sales_coefficient=Decimal("999.9999")))

        with Operations.context(MigrationContext.configure(connection)):
            migration["upgrade"]()

        widened = sa.Table("match_results", sa.MetaData(), autoload_with=connection)
        assert widened.c.sales_coefficient.type.precision == 14
        assert widened.c.sales_coefficient.type.scale == 4
        assert connection.execute(sa.select(widened.c.sales_coefficient)).scalar_one() == Decimal("999.9999")

        with Operations.context(MigrationContext.configure(connection)):
            connection.execute(widened.insert().values(id=2, sales_coefficient=Decimal("1500")))
            with pytest.raises(RuntimeError, match="不能缩小字段"):
                migration["downgrade"]()
            connection.execute(widened.delete().where(widened.c.id == 2))
            migration["downgrade"]()

        narrowed = sa.Table("match_results", sa.MetaData(), autoload_with=connection)
        assert narrowed.c.sales_coefficient.type.precision == 7
        assert connection.execute(sa.select(narrowed.c.sales_coefficient)).scalar_one() == Decimal("999.9999")
