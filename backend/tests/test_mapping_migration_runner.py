"""Regression for the encoded init-command URL rejected during MySQL rehearsal."""
import importlib.util
from pathlib import Path
import pytest
from sqlalchemy.engine import make_url

@pytest.mark.parametrize('password',['ordinary-test-password','test%password@part'])
def test_encoded_mysql_url_survives_alembic_config_interpolation(password):
    path=Path(__file__).resolve().parents[2]/'docs/mapping-previous-month-release-20261213/migrate.py'
    spec=importlib.util.spec_from_file_location('mapping_migration_runner',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    url=make_url('mysql+pymysql://audit@localhost/audit').set(password=password).update_query_dict({'init_command':'SET SESSION lock_wait_timeout=10'})
    value=url.render_as_string(hide_password=False)
    config=module.PercentSafeConfig()
    config.set_main_option('sqlalchemy.url',value)
    assert config.get_main_option('sqlalchemy.url')==value
    parsed=make_url(config.get_section('alembic')['sqlalchemy.url'])
    assert parsed.password==password
    assert parsed.query['init_command']=='SET SESSION lock_wait_timeout=10'
