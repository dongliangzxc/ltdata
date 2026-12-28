"""The create dialog has no model yet. Search must not require a pending group."""
import pytest

from app.models.schemas import MatchResult, MetadataSpec, ModelRecord, ModelSpec
from app.services.model_review import spec_version
from tests.test_model_review import harness
from tests.test_spec_suggestions import add


def browse(h, keyword="", field="备注", **params):
    return h.client.get("/api/models/spec-suggestions", params={
        "category_code": "tablet", "spec_name": field, "keyword": keyword, **params,
    })


def test_focus_search_scope_and_literals(harness):
    h = harness
    for args in [(' CPU ',), ('cpu',), ('CPU_A',), ('100%CPU',), ('CPU\\X',),
                 ('CPU-other', '备注', 'tablet', 'OTHER'), ('CPU-hidden', '备注', 'projector'),
                 ('CPU-old', '备注', 'tablet', 'B', 'inactive'), ('CPU-wrong', '屏幕'),
                 ('待补',), (' ',), ('\u3000未知',), ('NONE',), ('x' * 501,)]:
        add(h, *args)
    h.db.commit()
    before = h.db.query(ModelSpec).count()
    items = browse(h, clean_job_id=h.job).json()['items']
    assert len(items) == 5
    assert {s.lower() for s in items} == {'cpu', 'cpu_a', '100%cpu', 'cpu\\x', 'cpu-other'}
    assert browse(h, " cPu ", category_code=" TABLET ").json()["items"][0].lower() == "cpu"
    for keyword, expected in [('%', '100%CPU'), ('_', 'CPU_A'), ('\\', 'CPU\\X')]:
        assert browse(h, keyword).json() == {'items': [expected]}
    assert h.db.query(ModelSpec).count() == before
    assert all(m.match_status == "pending" for m in h.db.query(MatchResult))


def test_cap_exact_precedence_and_numeric(harness):
    h = harness
    for i in range(30):
        add(h, f"值{i:02}")
    for value in ["0", "3.1", "3.11", "3英寸", "NaN"]:
        add(h, value, "尺寸")
    h.db.commit()
    assert len(browse(h).json()['items']) == 20
    assert browse(h, "值29").json()['items'] == ["值29"]
    assert browse(h, field="尺寸").json()['items'] == ["0", "3.1"]
    assert browse(h, 'a' * 200).json() == {'items': []}
    assert browse(h, 'a' * 201).status_code == 422


@pytest.mark.parametrize('params,status', [
    ({'category_code': 'projector'}, 403), ({'clean_job_id': 9999}, 404),
    ({'clean_job_id': 0}, 422), ({'field': '不存在'}, 422),
    ({'field': 'a'*201}, 422), ({'category_code': ''}, 422),
])
def test_permissions_and_field_validation(harness, params, status):
    h = harness
    h.user.is_admin = 0
    h.user.category_permissions = ["tablet"]
    assert browse(h, **params).status_code == status
    assert browse(h, clean_job_id=h.other).status_code == 404
    assert browse(h, category_code="projector", clean_job_id=h.job).status_code == 422
    assert browse(h, clean_job_id=h.job).json() == {'items': []}
    assert h.db.query(ModelSpec).count() == 0


def test_creation_reuse_conflict_and_unchanged_version(harness):
    h = harness
    old = h.db.get(ModelRecord, h.model)
    before = spec_version(h.db, old)
    assert set(browse(h, field='屏幕').json()['items']) == {'LCD', 'OLED'}
    payload = dict(brand_code='B', model_code='SPEC1', category_code='tablet',
                   specs=[dict(spec_name='屏幕', spec_value='MicroLED'), dict(spec_name='备注', spec_value='新品')])
    url = f'/api/models?clean_job_id={h.job}'
    result = h.client.post(url, json=payload)
    assert result.status_code == 200, result.text
    assert '屏幕' in result.json()['missing_required_specs']
    assert browse(h, '新品').json()['items'] == ['新品']
    assert browse(h, 'micro', '屏幕').json()['items'] == ['MicroLED']
    assert h.db.query(MetadataSpec).filter_by(spec_name='屏幕').one().spec_values == 'LCD,OLED'
    payload['specs'][1]['spec_value'] = '重复失败'
    assert h.client.post(url, json=payload).status_code == 409
    assert browse(h, '重复失败').json()['items'] == []
    assert spec_version(h.db, old) == before
    assert h.db.query(ModelSpec).count() == 2
