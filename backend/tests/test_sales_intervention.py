"""Repeatable sales filtering regression: validation, scope, precedence and data integrity."""
from types import SimpleNamespace
import pytest
from app.models.schemas import Category, InterventionRule, RawDataRecord, CleanedDataRecord, FilteredItem
from app.core.auth_deps import get_current_user
from app.services.data_cleaner import run_clean, _matches_intervention_rule, _prepare_intervention_rule
from app.services.sales_condition import validate_sales_condition
from tests.test_intervention_rules_api import _make_client
from tests.test_data_cleaner import _make_file, _make_raw, _make_dispatch_job


@pytest.mark.parametrize('op,target,expected', [
    ('eq',0,[0]), ('lt',1,[0]), ('lte',1,[0,1]), ('gt',1,[2,2147483647]),
    ('gte',1,[1,2,2147483647]), ('between',None,[0,1]),
])
def test_comparisons_original_quantity_zero_missing_and_boundaries(op,target,expected):
    condition={'op':op,'min':0,'max':1} if op=='between' else {'op':op,'value':target}
    rule={'name':'销量过滤','conditions':{'sales_qty':condition}}
    prepared=_prepare_intervention_rule(rule)
    for value in [None,0,1,2,2147483647]:
        raw=RawDataRecord(sales_qty=value)
        assert _matches_intervention_rule(raw,rule)==(value in expected)
        assert _matches_intervention_rule(raw,prepared)==(value in expected)
    assert rule['conditions']['sales_qty']==condition  # do not mutate cached dicts


INVALID=[None,[],{}, {'op':'ne','value':0},{'op':[],'value':0},
         *[{'op':'eq','value':v} for v in [None,True,False,-1,0.5,2147483648,'abc','nan','Infinity',{},[]]],
         {'op':'between','min':2,'max':1},{'op':'between','min':0}, {'op':'between','min':0,'max':0.1}]


@pytest.mark.parametrize('condition',INVALID)
def test_invalid_api_create_and_patch_are_atomic(db,condition):
    client=_make_client(db);db.add(Category(code='paper',name='电子纸'));db.commit()
    payload={'name':'零销量','category_code':'paper','action':'filter','priority':1,'conditions':{'sales_qty':condition}}
    assert client.post('/api/rules/intervention-rules',json=payload).status_code==400
    assert db.query(InterventionRule).count()==0
    good={**payload,'conditions':{'sales_qty':{'op':'eq','value':0}}}
    created=client.post('/api/rules/intervention-rules',json=good).json()
    response=client.patch(f"/api/rules/intervention-rules/{created['id']}",json={'conditions':payload['conditions']})
    assert response.status_code==400
    assert client.get('/api/rules/intervention-rules').json()[0]['conditions']==good['conditions']


@pytest.mark.parametrize('condition',INVALID)
def test_malformed_legacy_sales_rule_never_filters_even_with_other_conditions(condition):
    rule={'name':'旧规则','conditions':{'item_name_contains_any':['电子纸'],'sales_qty':condition}}
    assert not _matches_intervention_rule(RawDataRecord(item_name='电子纸',sales_qty=0),rule)


def test_api_roundtrip_summary_toggle_remove_condition_and_scope(db):
    client=_make_client(db);db.add_all([Category(code='paper',name='电子纸'),Category(code='other',name='其他')]);db.commit()
    payload={'name':'零销量','category_code':'paper','action':'filter','priority':1,'conditions':{'sales_qty':{'op':'eq','value':'0'}}}
    created=client.post('/api/rules/intervention-rules',json=payload);assert created.status_code==201
    rule=created.json();assert rule['summary']=='销量 = 0';assert rule['conditions']['sales_qty']=={'op':'eq','value':0}
    url=f"/api/rules/intervention-rules/{rule['id']}"
    changed=client.patch(url,json={'conditions':{'sales_qty':{'op':'between','min':0,'max':2147483647}},'is_active':0}).json()
    assert changed['summary']=='销量 0 - 2147483647（含边界）' and changed['is_active']==0
    assert client.patch(url,json={'conditions':{'item_name_contains_any':['赠品']}}).json()['conditions']=={'item_name_contains_any':['赠品']}
    client.app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(is_admin=0,category_permissions=['other'],permissions=['processing_workbench'])
    assert client.get('/api/rules/intervention-rules',params={'category_code':'paper'}).status_code==403
    assert client.post('/api/rules/intervention-rules',json=payload).status_code==403
    assert client.patch(url,json={'is_active':1}).status_code==403
    assert client.delete(url).status_code==403
    assert client.get('/api/rules/intervention-rules').json()==[]
    client.app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(is_admin=1)
    assert client.delete(url).status_code==204


def test_zero_only_filter_archive_counts_and_original_data_unchanged(db):
    f=_make_file(db);zero=_make_raw(db,f.id,'电子纸0');zero.sales_qty=0
    zero.sales_amount=99;zero.price=100
    positive=_make_raw(db,f.id,'电子纸1');positive.sales_qty=1
    missing=_make_raw(db,f.id,'电子纸空');missing.sales_qty=None
    _,job=_make_dispatch_job(db,f.id,zero)
    # Snapshot contains all three inputs, not other task/file rows.
    from app.models.schemas import CleanJobItemRecord
    for raw in [zero,positive,missing]:db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code='projector',platform='jd'))
    db.add(InterventionRule(name='销量为0过滤',category_code='projector',action='filter',priority=1,conditions={'sales_qty':{'op':'eq','value':0}}));db.commit()
    before=[(r.id,r.sales_qty,r.sales_amount,r.price) for r in [zero,positive,missing]]
    assert run_clean(db,job.id,[f.id],{},dispatch_category_code='projector')==2
    archive=db.query(FilteredItem).one()
    assert archive.raw_data_id==zero.id and archive.intervention_rule_name=='销量为0过滤'
    assert '销量 = 0' in archive.matched_reason
    assert {r.raw_data_id for r in db.query(CleanedDataRecord)}=={positive.id,missing.id}
    assert (job.row_in,job.row_out,job.row_filtered)==(3,2,1)
    assert [(r.id,r.sales_qty,r.sales_amount,r.price) for r in [zero,positive,missing]]==before


@pytest.mark.parametrize('action,active,category,expected', [('filter',1,'projector',0),('allow',1,'projector',1),('filter',0,'projector',1),('filter',1,'other',1)])
def test_sales_rule_priority_action_activation_and_category(db,action,active,category,expected):
    f=_make_file(db);raw=_make_raw(db,f.id,'电子纸');raw.sales_qty=0
    _,job=_make_dispatch_job(db,f.id,raw)
    db.add(InterventionRule(name='先执行',category_code=category,action=action,is_active=active,priority=1,conditions={'sales_qty':{'op':'eq','value':0}}))
    if action=='allow':db.add(InterventionRule(name='后过滤',category_code='projector',action='filter',priority=2,conditions={'sales_qty':{'op':'eq','value':0}}))
    db.commit()
    assert run_clean(db,job.id,[f.id],{},dispatch_category_code='projector')==expected


@pytest.mark.parametrize('qty,title,price,brand,match',[(0,'电子纸',100,'QA',True),(1,'电子纸',100,'QA',False),(0,'平板',100,'QA',False),(0,'电子纸',201,'QA',False),(0,'电子纸',100,'OTHER',False),(None,'电子纸',100,'QA',False)])
def test_sales_combines_with_existing_name_price_and_brand_as_and(qty,title,price,brand,match):
    rule={'name':'组合','conditions':{'sales_qty':{'op':'eq','value':0},'item_name_contains_any':['电子纸'],'reference_price':{'op':'lte','value':200},'brand_in':['QA']}}
    assert _matches_intervention_rule(RawDataRecord(sales_qty=qty,item_name=title,price=price,brand_raw=brand),rule)==match


def test_numeric_normalization_is_exact():
    assert validate_sales_condition({'op':'eq','value':'2147483647'})['value']==2147483647
    assert validate_sales_condition({'op':'eq','value':0.0})['value']==0


def test_sales_rules_use_committed_changes_across_warm_process_sessions(db,monkeypatch):
    from sqlalchemy.orm import Session
    from app.services import rawdata_cache
    from app.services.data_cleaner import _load_intervention_rules
    monkeypatch.setattr(rawdata_cache,'_enabled',True)
    rawdata_cache.invalidate_rawdata_cache()
    def read():
        with Session(db.get_bind()) as other:
            return _load_intervention_rules(other,'paper')
    try:
        assert read()==[]  # Warm an empty rule set before another process writes.
        rule=InterventionRule(name='最新销量',category_code='paper',action='filter',priority=1,conditions={'sales_qty':{'op':'eq','value':0}})
        db.add(rule);db.commit()
        assert read()[0]['conditions']['sales_qty']['value']==0
        rule.conditions={'sales_qty':{'op':'eq','value':1}};db.commit()
        assert read()[0]['conditions']['sales_qty']['value']==1
        rule.is_active=0;db.commit();assert read()==[]
        rule.is_active=1;rule.action='allow';db.commit()
        assert read()[0]['action']=='allow'
        rule.category_code='other';db.commit();assert read()==[]
        rule.category_code='paper';db.commit();assert len(read())==1
        db.delete(rule);db.commit();assert read()==[]
    finally:
        rawdata_cache.invalidate_rawdata_cache()


def test_incremental_sales_filter_keeps_existing_adjustments_and_other_task(db):
    from app.models.schemas import CleanJobItemRecord, CleanJobRecord
    f=_make_file(db);old=_make_raw(db,f.id,'已有电子纸');old.sales_qty=1
    new_zero=_make_raw(db,f.id,'新增0');new_zero.sales_qty=0
    new_positive=_make_raw(db,f.id,'新增1');new_positive.sales_qty=1
    _,job=_make_dispatch_job(db,f.id,old)
    other=CleanJobRecord(file_ids=[f.id],category_code='other',status='reviewing');db.add(other);db.flush()
    for raw in [old,new_zero,new_positive]:db.add(CleanJobItemRecord(clean_job_id=job.id,raw_data_id=raw.id,category_code='projector',platform='jd'))
    saved=CleanedDataRecord(clean_job_id=job.id,raw_data_id=old.id,item_id=old.item_id,month=old.month,shop_name=old.shop_name,sales_qty=1,corrected_sales_qty=0)
    other_saved=CleanedDataRecord(clean_job_id=other.id,raw_data_id=new_zero.id,sales_qty=0,corrected_sales_qty=99)
    db.add_all([saved,other_saved,InterventionRule(name='零销量',category_code='projector',action='filter',priority=1,conditions={'sales_qty':{'op':'eq','value':0}})]);db.commit()
    assert run_clean(db,job.id,[f.id],{},dispatch_category_code='projector',raw_data_ids=[new_zero.id,new_positive.id],update_job_counts=False)==1
    assert db.query(FilteredItem).one().raw_data_id==new_zero.id
    assert saved.corrected_sales_qty==0 and other_saved.corrected_sales_qty==99
    assert {r.raw_data_id for r in db.query(CleanedDataRecord).filter_by(clean_job_id=job.id)}=={old.id,new_positive.id}


def test_no_workbench_permission_cannot_read_or_change_intervention_rules(db):
    client=_make_client(db);db.add(Category(code='paper',name='电子纸'))
    rule=InterventionRule(name='禁止越权',category_code='paper',action='filter',conditions={'sales_qty':{'op':'eq','value':0}})
    db.add(rule);db.commit()
    client.app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(is_admin=0,category_permissions=['paper'],permissions=['product_management'])
    for method,url,payload in [
        ('get','/api/rules/intervention-rules',None),
        ('get','/api/rules/intervention-rules/category-count?category_code=paper',None),
        ('post','/api/rules/intervention-rules',{'name':'禁止','category_code':'paper','action':'filter','conditions':{'sales_qty':{'op':'eq','value':0}}}),
        ('patch',f'/api/rules/intervention-rules/{rule.id}',{'is_active':0}),
        ('delete',f'/api/rules/intervention-rules/{rule.id}',None),
        ('post','/api/rules/intervention-rules/bulk-delete',{'category_code':'paper'}),
    ]:
        res=client.request(method,url,**({'json':payload} if payload is not None else {}))
        assert res.status_code==403
    assert db.query(InterventionRule).count()==1 and rule.is_active==1
