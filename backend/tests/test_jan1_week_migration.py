from pathlib import Path
import importlib.util
import pytest
from sqlalchemy import create_engine, text, inspect, Integer, SmallInteger
from alembic.migration import MigrationContext
from alembic.operations import Operations


def migration(connection):
    path=Path(__file__).resolve().parents[1]/'alembic/versions/p93a1b2c3d4e5_jan1_year_weeks.py'
    spec=importlib.util.spec_from_file_location('jan1_migration',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    module.op=Operations(MigrationContext.configure(connection));return module


def test_widen_resume_preserve_indexes_values_and_downgrade_guard():
    engine=create_engine('sqlite:///:memory:')
    with engine.begin() as c:
        tables=['raw_data','cleaned_data','clean_jobs','published_items']
        for name in tables:
            c.execute(text(f'CREATE TABLE {name}(id INTEGER PRIMARY KEY, week_of_month SMALLINT NOT NULL DEFAULT 0, marker TEXT)'))
            c.execute(text(f'CREATE INDEX ix_{name}_week ON {name}(week_of_month)'))
            c.execute(text(f"INSERT INTO {name} VALUES(1,0,'月度'),(2,2,'历史第2周')"))
        m=migration(c);m.upgrade();m.upgrade()
        for name in tables:
            assert isinstance(next(x['type'] for x in inspect(c).get_columns(name) if x['name']=='week_of_month'),Integer)
            assert list(c.execute(text(f'SELECT * FROM {name} ORDER BY id')))==[(1,0,'月度'),(2,2,'历史第2周')]
            assert inspect(c).get_indexes(name)[0]['column_names']==['week_of_month']
        c.execute(text("INSERT INTO published_items VALUES(3,202701,'2027W01')"))
        with pytest.raises(RuntimeError,match='禁止缩小'):m.downgrade()
        assert all(not isinstance(next(x['type'] for x in inspect(c).get_columns(n) if x['name']=='week_of_month'),SmallInteger) for n in tables)
        c.execute(text('DELETE FROM published_items WHERE id=3'));m.downgrade()
        assert all(isinstance(next(x['type'] for x in inspect(c).get_columns(n) if x['name']=='week_of_month'),SmallInteger) for n in tables)
    engine.dispose()
