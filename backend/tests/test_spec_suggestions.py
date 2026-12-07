"""Suggestions are read-only, task/category/field scoped and validated."""
import pytest
from sqlalchemy import event
from tests.test_model_review import harness
from app.models.schemas import ModelRecord, ModelSpec, MatchResult, MetadataSpec
from app.services.spec_suggestions import spec_suggestions


def ready(h):
    for r in h.db.query(MatchResult).filter(MatchResult.id.in_(h.rows[:2])):
        r.model_id, r.match_status = h.model, 'attrs_pending'
    h.db.commit()


def add(h, value, field='备注', category='tablet', brand='B', status='active'):
    m = ModelRecord(category_code=category, brand_code=brand, model_code=f'm{h.db.query(ModelRecord).count()}', status=status)
    h.db.add(m); h.db.flush()
    h.db.add(ModelSpec(model_id=m.id, spec_name=field, spec_value=value)); h.db.flush()


def get(h, keyword, field='备注', **kwargs):
    return h.client.get(h.path+'/spec-suggestions', params={'model_id':h.model, 'spec_name':field, 'keyword':keyword, **kwargs})


def test_scope_dedup_order_and_no_writes(harness):
    h=harness;ready(h)
    for args in [(' CPU-X ',),('CPU-X',),('CPU-Y','备注','tablet','OTHER'),('preCPU','备注'),
                 ('CPU-Z','备注','projector'),('CPU-OLD','备注','tablet','B','inactive'),('CPU-other','屏幕')]: add(h,*args)
    add(h,'CPU-Z','备注','tablet','B')
    h.db.commit();before=[(r.id,r.match_status,r.model_id)for r in h.db.query(MatchResult)]
    assert get(h,'cpu').json()['items']==['CPU-X','CPU-Z','CPU-Y','preCPU']
    assert get(h,'cpu-y').json()['items']==['CPU-Y']
    assert get(h,'').json()=={'items':[]}
    assert [(r.id,r.match_status,r.model_id)for r in h.db.query(MatchResult)]==before


@pytest.mark.parametrize('keyword,expected', [('',''),('%','100%CPU'),('_','CPU_A'),('\\','CPU\\A')])
def test_empty_and_literal_sql_wildcards(harness,keyword,expected):
    h=harness;ready(h)
    for v in ['100%CPU','CPU_A','CPU\\A','other']:add(h,v)
    h.db.commit();assert get(h,keyword).json()['items']==([expected]if expected else [])


def test_numeric_invalid_history_and_limits(harness):
    h=harness;ready(h)
    for v in ['11','11.5','11.55','11英寸','NaN','Infinity','-','未知','待补','null']:add(h,v,'尺寸')
    h.db.commit();assert get(h,'11','尺寸').json()['items']==['11','11.5']
    for n in range(35):add(h,f'候选{n:02}')
    h.db.commit();r=get(h,'候选');assert r.status_code==200 and len(r.json()['items'])==20


@pytest.mark.parametrize('multiple',[0,1])
def test_enum_uses_current_definition_not_history(harness,multiple):
    h=harness;ready(h);d=h.db.query(MetadataSpec).filter_by(spec_name='屏幕').one();d.single_select=not multiple
    add(h,'LED','屏幕');h.db.commit()
    assert get(h,'L','屏幕').json()['items']==['LCD','OLED']
    assert get(h,'LED','屏幕').json()['items']==['OLED']


@pytest.mark.parametrize('value',['未知','待补','-','--','n/a','NULL','none','   '])
def test_placeholder_history_is_not_suggested(harness,value):
    h=harness;ready(h);add(h,value);h.db.commit()
    assert get(h,value.strip()or' ').json()['items']==[]


def test_permissions_model_state_and_field_validation(harness):
    h=harness;ready(h)
    assert get(h,'a','不存在').status_code==422
    assert get(h,'a',model_id=999).status_code==404
    assert get(h,'a'*201).status_code==422
    h.user.is_admin=0;h.user.category_permissions=['projector']
    assert get(h,'a').status_code==404
    h.user.is_admin=1
    h.db.get(ModelRecord,h.model).status='inactive';h.db.commit()
    assert get(h,'a').status_code==404
    h.db.get(ModelRecord,h.model).status='active'
    for r in h.db.query(MatchResult):r.match_status='model_pending'
    h.db.commit();assert get(h,'a').status_code==409


def test_service_uses_one_query_and_does_not_stop_at_invalid_first_page(harness):
    h=harness;ready(h)
    for n in range(110):add(h,f'110bad{n}','尺寸')
    add(h,'119','尺寸');h.db.commit()
    d=h.db.query(MetadataSpec).filter_by(spec_name='尺寸').one();m=h.db.get(ModelRecord,h.model)
    statements=[]
    def record(conn,cursor,statement,params,context,many):statements.append(statement)
    event.listen(h.db.bind,'before_cursor_execute',record)
    try:assert spec_suggestions(h.db,m,d,'11')==['119']
    finally:event.remove(h.db.bind,'before_cursor_execute',record)
    assert len(statements)==1


def test_unicode_whitespace_and_case_are_deduplicated(harness):
    h=harness;ready(h)
    for value in [' CPU-X ', '\u00a0CPU-X\u00a0', 'cpu-x', '\u3000CPU-X\u3000']:add(h,value)
    h.db.commit();assert get(h,'cpu').json()['items']==['CPU-X']
