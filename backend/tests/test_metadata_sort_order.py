"""Specification order: persistence, permissions, compatibility and downstream data."""
import importlib.util
import io
from pathlib import Path

import pandas as pd
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations

from tests.test_metadata_api import client, seed_categories
from app.models.schemas import MetadataSpec, ModelRecord, ModelSpec, Category, RawDataRecord, MatchResult
from app.services.model_review import model_spec_states, spec_version
from app.services.exporter import export_match_job
from app.core.config import settings


def payload(name="屏幕", category="TV", **extra):
    return dict(category_code=category, spec_name=name, spec_type="文本型", **extra)


def test_category_order_pagination_search_and_legacy_update(client):
    client.current_user.is_admin = 1
    with client.Session() as db:
        seed_categories(db)
        db.commit()
    ids = []
    for name, order in [("Z", 10), ("B", 0), ("A", 0), ("C", 2147483647)]:
        r = client.post('/api/metadata', json=payload(name, sort_order=order))
        assert r.status_code == 200
        ids.append(r.json()['id'])
    other = client.post('/api/metadata', json=payload('Z', 'AC', sort_order=2)).json()
    read = lambda **kw: client.get('/api/metadata', params=dict(category_code='TV', **kw)).json()
    assert [x['spec_name'] for x in read()['items']] == ['A', 'B', 'Z', 'C']
    assert [x['spec_name'] for x in read(page=2, page_size=2)['items']] == ['Z', 'C']
    assert read(spec_name='Z')['items'][0]['sort_order'] == 10
    assert client.put(f'/api/metadata/{ids[0]}', json=payload('Z', sort_order=0)).status_code == 200
    assert [x['spec_name'] for x in read()['items']] == ['A', 'B', 'Z', 'C']
    assert client.put(f'/api/metadata/{ids[0]}', json=payload('Z', sort_order=3)).status_code == 200
    assert client.put(f'/api/metadata/{ids[0]}', json=payload('Z')).json()['sort_order'] == 3
    assert client.get('/api/metadata', params={'category_code':'AC'}).json()['items'][0] == other
    assert client.delete(f'/api/metadata/{ids[0]}').status_code == 200
    assert read()['total'] == 3


@pytest.mark.parametrize('value', [-1, 2147483648, 1.1, '1', None, True])
def test_invalid_order_never_writes(client, value):
    with client.Session() as db:
        seed_categories(db)
        db.commit()
    assert client.post('/api/metadata', json=payload(sort_order=value)).status_code == 422
    assert client.get('/api/metadata').json()['total'] == 0


def test_permission_move_duplicate_and_missing_are_atomic(client):
    with client.Session() as db:
        seed_categories(db)
        db.add_all([MetadataSpec(**payload('A'), sort_order=4), MetadataSpec(**payload('B', 'AC'), sort_order=8)])
        db.commit()
        rows = {x.category_code: x.id for x in db.query(MetadataSpec)}
    assert client.put(f'/api/metadata/{rows["AC"]}', json=payload('B','AC',sort_order=1)).status_code == 403
    assert client.put(f'/api/metadata/{rows["TV"]}', json=payload('A','AC',sort_order=1)).status_code == 403
    assert client.put('/api/metadata/99999', json=payload(sort_order=1)).status_code == 404
    client.current_user.is_admin = 1
    assert client.put(f'/api/metadata/{rows["TV"]}', json=payload('B','AC',sort_order=1)).status_code == 409
    with client.Session() as db:
        assert [(x.category_code,x.sort_order) for x in db.query(MetadataSpec).order_by(MetadataSpec.id)] == [('TV',4),('AC',8)]


def test_import_preserves_order_and_defaults_new_fields(client):
    with client.Session() as db:
        seed_categories(db)
        db.add(MetadataSpec(**payload('A'), sort_order=17))
        db.commit()
    b = io.BytesIO()
    pd.DataFrame([{'品类码':'TV','规格名称':x,'规格类型':'文本型','规格值':'NEW'} for x in ['A','B']]).to_excel(b, index=False, sheet_name='元数据')
    files = {'file': ('fields.xlsx', b.getvalue(), 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')}
    assert client.post('/api/metadata/preview', files=files).status_code == 200
    assert client.post('/api/metadata/import', files=files).status_code == 200
    rows = client.get('/api/metadata').json()['items']
    assert [(x['spec_name'],x['sort_order'],x['spec_values']) for x in rows] == [('B',0,'NEW'),('A',17,'NEW')]


def test_order_changes_missing_list_but_not_version_values_or_completion(db):
    model = ModelRecord(category_code='TV', brand_code='QA', model_code='QA')
    a,b = [MetadataSpec(**payload(x), sort_order=order, required=1) for x,order in [('A',10),('Z',0)]]
    db.add_all([model,a,b]);db.commit()
    before = spec_version(db, model)
    assert model_spec_states(db,[model])[model.id]['missing_required_specs'] == ['Z','A']
    a.sort_order=0;b.sort_order=10;db.commit()
    assert spec_version(db, model) == before
    state = model_spec_states(db,[model])[model.id]
    assert state['missing_required_specs'] == ['A','Z']
    assert not state['attributes_complete']
    db.add_all([ModelSpec(model_id=model.id,spec_name=x,spec_value='OK') for x in ['A','Z']]);db.commit()
    assert model_spec_states(db,[model])[model.id]['attributes_complete']


def test_export_column_order_and_values(db, tmp_path, monkeypatch):
    monkeypatch.setattr(settings,'EXPORT_DIR',str(tmp_path))
    model=ModelRecord(category_code='TV',brand_code='QA',model_code='QA')
    raw=RawDataRecord(file_id=1,platform='jd',month=202611,item_id='QA',item_name='QA')
    db.add_all([Category(code='TV',name='电视'),model,raw,MetadataSpec(**payload('A'),sort_order=10),MetadataSpec(**payload('Z'),sort_order=0)])
    db.flush()
    db.add_all([ModelSpec(model_id=model.id,spec_name=x,spec_value=x+'-value') for x in ['A','Z']])
    db.add(MatchResult(clean_job_id=1,raw_data_id=raw.id,model_id=model.id,match_status='confirmed',is_disabled=0));db.commit()
    result=export_match_job(db,1)
    frame=pd.read_excel(result[0]['path'],sheet_name='电视-已处理')
    assert list(frame.columns).index('Z') < list(frame.columns).index('A')
    assert frame['Z'][0]=='Z-value' and frame['A'][0]=='A-value'


def test_migration_preserves_old_rows_and_supports_rollback():
    engine=sa.create_engine('sqlite:///:memory:')
    path=Path(__file__).parents[1]/'alembic/versions/p88a1b2c3d4e5_metadata_sort_order.py'
    spec=importlib.util.spec_from_file_location('sort_migration',path)
    migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    with engine.begin() as conn:
        conn.exec_driver_sql('CREATE TABLE metadata_specs (id INTEGER PRIMARY KEY, spec_name TEXT)')
        conn.exec_driver_sql("INSERT INTO metadata_specs VALUES (1, 'old')")
        migration.op=Operations(MigrationContext.configure(conn))
        migration.upgrade()
        assert conn.exec_driver_sql('SELECT spec_name,sort_order FROM metadata_specs').one()==('old',0)
        migration.downgrade()
        assert conn.exec_driver_sql('SELECT * FROM metadata_specs').one()==(1,'old')


from tests.test_model_review import harness, select


def test_review_detail_and_group_use_order_without_invalidating_version(harness):
    h = harness
    definitions = h.db.query(MetadataSpec).filter_by(category_code='tablet').all()
    orders = {'备注': 0, '屏幕': 1, '尺寸': 2}
    for definition in definitions:
        definition.sort_order = orders[definition.spec_name]
    h.db.commit()
    assert all(r.status_code == 200 for r in select(h))
    url = h.path+'/items?key='+str(h.model)+'&status=model_pending'
    group = h.client.get(url).json()
    assert [x['spec_name'] for x in group['definitions']] == ['备注','屏幕','尺寸']
    detail = h.client.get(f'/api/match/items/{h.rows[0]}/review-detail').json()
    assert [x['spec_name'] for x in detail['metadata_specs']] == ['备注','屏幕','尺寸']
    for definition in definitions:
        definition.sort_order = 0
    h.db.commit()
    after = h.client.get(url).json()
    assert after['version'] == group['version']
    assert after['specs'] == group['specs']
    assert [x['spec_name'] for x in after['definitions']] == sorted(orders)
