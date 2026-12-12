"""Exercise the committed image and real HTTP routes on disposable MySQL only."""
import json
import threading
import time
import urllib.request
import urllib.error
from urllib.parse import urlencode

import uvicorn
from sqlalchemy import text
from app.core.config import settings
from app.core.security import create_access_token
from app.models.database import Base, engine, SessionLocal
from app.models.analytics_db import AnalyticsBase, analytics_engine
from app.models.schemas import (User, Category, BrandRecord, ModelRecord, UploadFileRecord,
    CleanJobRecord, RawDataRecord, MatchResult, MatchResultCandidate, FilteredItem, ItemUrlMapping)

assert '@multi-search-mysql/' in settings.DATABASE_URL
assert '@multi-search-mysql/' in settings.ANALYTICS_DATABASE_URL
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:
    assert 'STRICT_TRANS_TABLES' in c.execute(text('SELECT @@sql_mode')).scalar()

with SessionLocal() as db:
    db.add_all([User(username='mysql_search_admin', hashed_password='unused-disposable-account', is_active=1, is_admin=1),
                User(username='mysql_search_limited', hashed_password='unused-disposable-account', is_active=1,
                     is_admin=0, permissions=['processing_workbench'], category_permissions=['camera']),
                Category(code='camera', name='摄像头'), Category(code='tablet', name='平板'),
                BrandRecord(brand_code='HUAWEI', brand_name='华牌'), BrandRecord(brand_code='MI', brand_name='米牌')])
    upload = UploadFileRecord(filename='mysql-search-disposable.csv', status='done')
    jobs = [CleanJobRecord(category_code=c, dispatch_category_code=c, file_ids=[], status='reviewing') for c in ['camera','tablet']]
    models = [ModelRecord(brand_code=b, category_code='camera', model_code=code, series=series, status='active')
              for b,code,series in [('HUAWEI','A01','Alpha'),('MI','B02','Beta')]]
    db.add_all([upload,*jobs,*models]);db.flush()
    raw_ids=[];match_ids=[]
    for i,(item_id,name,brand,shop,status) in enumerate([
        ('00123456789012345678','眼镜','Huawei/华为','甲店','pending'),
        ('3640809532231421489','平板','Xiaomi/小米','乙店','pending'),
        ('OTHER%_ID','其他','其他','丙店','text_only'),
        ('LEGACY','旧记录',None,None,'pending'),
        ('00123-HIDDEN','隐藏商品','Huawei/华为','甲店','pending'),
    ]):
        raw=RawDataRecord(file_id=upload.id, platform='jd', month=202612, country_code='CN',
                          item_id=item_id, item_url=f'https://item.jd.com/{item_id}.html',
                          item_name=name, brand_raw=brand, shop_name=shop,
                          price=(100 if i==0 else 200), sales_qty=10)
        db.add(raw);db.flush();raw_ids.append(raw.id)
        mr=MatchResult(clean_job_id=jobs[int(i==4)].id,raw_data_id=raw.id,
                       model_id=models[i].id if i<2 else None,match_status=status,
                       matched_by='auto',match_source='s1',brand_identified=1)
        db.add(mr);db.flush();match_ids.append(mr.id)
        if i<2:db.add(MatchResultCandidate(match_result_id=mr.id,model_id=models[0].id,rank=1,score=99,match_source='s1'))
        if i in [0,2]:db.add(FilteredItem(clean_job_id=jobs[0].id,raw_data_id=raw.id))
    db.commit();job=jobs[0].id;hidden=jobs[1].id;model=models[0].id

from app.main import app
server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18000,log_level='warning',lifespan='off'))
thread=threading.Thread(target=server.run,daemon=True);thread.start()
for _ in range(200):
    if server.started:break
    time.sleep(.05)
assert server.started
tokens={name:create_access_token('mysql_search_'+name) for name in ['admin','limited']}
checks=[]
def api(path,method='GET',body=None,user='admin'):
    request=urllib.request.Request('http://127.0.0.1:18000'+path,
        headers={'Authorization':'Bearer '+tokens[user],'Content-Type':'application/json'},
        method=method,data=json.dumps(body).encode() if body is not None else None)
    try:
        with urllib.request.urlopen(request,timeout=30) as r:return r.status,json.load(r)
    except urllib.error.HTTPError as e:return e.code,json.load(e)
def get(endpoint,params):
    status,body=api(f'/api/match/{job}/{endpoint}?'+urlencode(params));assert status==200,(status,body);return body
try:
    fields=[('item_id','00123456789012345678 3640809532231421489'),('brand_raw','华为 小米'),
            ('brand_code','huawei 米牌'),('item_name','眼镜 平板'),('shop_name','甲店 乙店'),
            ('model_code','A01 B02'),('series','Alpha Beta')]
    for field,keyword in fields:
        params=dict(search_by=field,keyword=keyword,status='pending')
        assert get('summary',params)['total']==2
        q=get('pending',params);assert q['total']==2 and {r['id'] for r in q['items']}==set(match_ids[:2])
        assert get('batch-confirm/preview',dict(params,tab='pending'))['total_valid']==2
    checks.append('all seven fields: real queue/summary/batch preview OR agreement and task isolation')
    for separator in [' ','\n','\t',',','，',';','；','、']:
        assert get('summary',dict(search_by='brand_raw',keyword='Huawei'+separator+'Xiaomi'))['total']==2
    checks.append('all separators including pasted whitespace')
    for keyword,total in [('00123 001234',1),(' ,；、',4),('%_',1),('%',1),('_',1),('not-found',0)]:
        assert get('summary',dict(search_by='item_id',keyword=keyword))['total']==total
    checks.append('leading zero/long ID, overlapping terms, empty delimiters, literal SQL wildcard and empty result')
    params=dict(search_by='brand_raw',keyword='Huawei Xiaomi',status='pending',page_size=1,sort_by='price_desc')
    assert get('pending',params)['items'][0]['id']==match_ids[1]
    assert get('pending',dict(params,page=2))['items'][0]['id']==match_ids[0]
    assert get('pending',dict(params,price_min=100,price_max=100,sales_min=10,sales_max=10))['total']==1
    checks.append('real MySQL empty-value sorting, pagination and AND price/sales boundary filters')
    for field,keyword in [('item_id','00123 OTHER'),('brand_raw','华为 其他'),('item_name','眼镜 其他')]:
        status,body=api('/api/rules/filtered-items?'+urlencode(dict(clean_job_id=job,search_by=field,keyword=keyword)))
        assert status==200 and body['total']==2
    checks.append('filtered archive ID/brand/name OR query')
    filter_payload=dict(tab='pending',search_by='item_id',keyword=fields[0][1])
    for action,status_key in [('ignore','ignored'),('restore','pending'),('exclude','excluded')]:
        status,body=api(f'/api/match/{job}/batch-{action}','POST',dict(mode='filter',filter=filter_payload))
        assert status==200 and body['total']==2,(action,status,body)
        summary=get('summary',dict(search_by='item_id',keyword=fields[0][1]));assert summary[status_key]==2
        filter_payload['tab']=status_key
    for match_id in match_ids[:2]:
        status,body=api(f'/api/match/items/{match_id}/revert','POST',{})
        assert status==200 and body['match_status']=='pending',(status,body)
    filter_payload['tab']='pending'
    assert get('summary',dict(search_by='item_id',keyword=fields[0][1]))['pending']==2
    checks.append('filter-mode two-ID batch ignore/restore/exclude, per-item exclusion revert and scoped counters')
    status,body=api(f'/api/match/{job}/batch-confirm','POST',dict(mode='filter',filter=filter_payload,model_id=model))
    assert status==200 and body['success']==2,(status,body)
    with SessionLocal() as db:
        assert all(db.get(MatchResult,mid).match_status=='confirmed' for mid in match_ids[:2])
        assert db.get(MatchResult,match_ids[-1]).match_status=='pending'
        mappings=db.query(ItemUrlMapping).all();assert len(mappings)==2 and all(r.model_id==model for r in mappings)
        assert db.get(RawDataRecord,raw_ids[0]).item_id=='00123456789012345678'
        assert db.get(RawDataRecord,raw_ids[1]).item_id=='3640809532231421489'
    checks.append('filter confirmation, exact URL mappings, long-ID storage, unrelated task state preserved')
    assert api(f'/api/match/{hidden}/summary?search_by=item_id&keyword=00123','GET',user='limited')[0]==404
    assert api(f'/api/match/{hidden}/pending?search_by=item_id&keyword=00123','GET',user='limited')[0]==404
    assert api(f'/api/match/{hidden}/batch-ignore','POST',dict(mode='filter',filter=filter_payload),user='limited')[0]==404
    checks.append('real middleware and category authorization on list/counter/batch')
    print(json.dumps({'status':'passed','mysql_strict_mode':True,'isolated_database':True,'checks':checks},ensure_ascii=False))
finally:
    server.should_exit=True;thread.join(timeout=10)
