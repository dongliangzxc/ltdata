"""Real MySQL migration, atomic monthly upserts, locks, permissions and real worker."""
import json,sys,time
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import text,inspect
from sqlalchemy.exc import IntegrityError,OperationalError
from fastapi import HTTPException
from app.models.database import engine,SessionLocal
from app.models.schemas import ItemUrlMapping,ItemUrlMappingIn,MatchResult,CleanJobRecord,CleanTaskRun
from app.services.url_mapping_importer import upsert_url_import_rows
from app.services.url_mapping_enablement import is_mapping_enabled
from app.api.url_mapping_api import bulk_set_url_mapping_status,UrlMappingBulkStatusPayload,create_url_mapping,update_url_mapping
from app.services.clean_task_queue import enqueue_clean_job
from app.services import matcher
from alembic import command
from alembic.config import Config
assert engine.url.database.startswith('mapping_')
phase=sys.argv[1];meta=json.loads(Path('/qa/mysql-baseline.json').read_text());admin=SimpleNamespace(is_admin=1,category_permissions=[]);checks=[]
def passed(s):checks.append(s);print('PASS',s,flush=True)
def get(db,item,period):return db.query(ItemUrlMapping).filter_by(platform='jd',item_id=item,data_period=period).one()
def status(value,item='222',period=0):
 with SessionLocal() as db:
  row=get(db,item,period);return bulk_set_url_mapping_status(UrlMappingBulkStatusPayload(category_code='headphone',processing_month=202611,include_ids=[row.id],is_enabled=value),db,admin)
def payload(item,month,model):return dict(platform='jd',item_id=item,item_url='https://item.jd.com/'+item+'.html',category_code='headphone',brand_code='QA',model_id=model,price=100,source='url_import',data_year=2026 if month else None,data_month=month)
def match(job,expected):
 with SessionLocal() as db:
  rows=db.query(MatchResult).filter_by(clean_job_id=job).all();assert len(rows)==1
  assert (rows[0].match_status,rows[0].model_id)==(('url_matched',expected) if expected else ('pending',None))
if phase=='policy':
 with engine.connect() as c:
  assert c.execute(text('SELECT version_num FROM alembic_version')).scalar()=='p92a1b2c3d4e5'
  old=[{k:str(v) if v is not None else None for k,v in r._mapping.items() if k!='data_period'} for r in c.execute(text('SELECT * FROM item_url_mappings ORDER BY id'))]
  expected=[{k:str(v) if v is not None else None for k,v in r.items()} for r in meta['old']];assert old==expected
  assert c.execute(text('SELECT data_period FROM item_url_mappings ORDER BY id')).scalars().all()==[202608,0,202610,202612]
 passed('p91→p92 real MySQL generated key and all original fields preserved')
 with SessionLocal() as db:
  assert upsert_url_import_rows(db,[payload('111',5,meta['may'])],{'data_year','data_month'})==(1,0,0);db.commit()
  may=get(db,'111',202605);may.enablement_auto=0;may.is_enabled=0;db.commit()
  assert upsert_url_import_rows(db,[payload('111',5,meta['may'])],{'data_year','data_month'})==(0,1,0);db.commit();db.refresh(may);assert may.enablement_auto==0 and may.is_enabled==0
  assert get(db,'111',202608).model_id==meta['august'];assert db.query(ItemUrlMapping).filter_by(item_id='111').count()==2
 status(None,'111',202605)
 passed('out-of-order monthly import retains August/May, same-month retry preserves manual state')
 with SessionLocal() as db:
  assert upsert_url_import_rows(db,[payload('222',None,meta['may'])],set())==(0,1,0);db.commit()
  db.add(ItemUrlMapping(platform='jd',item_id='222'))
  try:db.commit()
  except IntegrityError:db.rollback()
  else:raise AssertionError('MySQL NULL duplicate was not rejected')
  assert db.query(ItemUrlMapping).filter_by(item_id='222').count()==1
 passed('undated duplicates rejected by the actual MySQL unique generated key')
 with SessionLocal() as db:
  u=get(db,'222',0);assert is_mapping_enabled(u,202611)
  upsert_url_import_rows(db,[payload('222',10,meta['august'])],{'data_year','data_month'});db.commit();assert not is_mapping_enabled(u,202611)
 status(False,'222',202610)
 with SessionLocal() as db:assert not is_mapping_enabled(get(db,'222',0),202611)
 status(True)
 with SessionLocal() as db:assert is_mapping_enabled(get(db,'222',0),202611)
 status(None)
 with SessionLocal() as db:assert not is_mapping_enabled(get(db,'222',0),202611);db.delete(get(db,'222',202610));db.commit();assert is_mapping_enabled(get(db,'222',0),202611)
 passed('per-link fallback, no bypass of manual disable, manual exception and restore-auto')
 with SessionLocal() as db:
  for name,key in [('september','august'),('june','may'),('september','august')]:matcher.run_match(db,meta['jobs'][name]);match(meta['jobs'][name],meta[key])
 passed('September→June→September matching reads each actual month')
 with SessionLocal() as db:
  before=db.query(ItemUrlMapping).count()
  try:create_url_mapping(ItemUrlMappingIn(platform='jd',item_id='111',model_id=meta['may'],data_year=2026,data_month=5),db,admin)
  except HTTPException as e:assert e.status_code==409
  else:raise AssertionError('Expected same-month conflict')
  may=get(db,'111',202605)
  try:update_url_mapping(may.id,ItemUrlMappingIn(platform='jd',item_id='111',model_id=meta['may'],data_year=2026,data_month=8),db,admin)
  except HTTPException as e:assert e.status_code==409
  else:raise AssertionError('Expected edit-month conflict')
  assert db.query(ItemUrlMapping).count()==before and get(db,'111',202608).model_id==meta['august']
  for user,body,wanted in [(SimpleNamespace(is_admin=0,category_permissions=['headphone']),dict(category_code='camera',is_enabled=False),403),(admin,dict(category_code='headphone',expected_count=900,is_enabled=False),409)]:
   try:bulk_set_url_mapping_status(UrlMappingBulkStatusPayload(**body),db,user)
   except HTTPException as e:assert e.status_code==wanted;db.rollback()
   else:raise AssertionError(wanted)
 passed('real MySQL duplicate/edit conflicts, permission and expected-count checks preserve rows')
 with SessionLocal() as holder:
  locked=holder.query(ItemUrlMapping).filter_by(item_id='111',data_period=202605).with_for_update().one();before=float(locked.price)
  def contend():
   with SessionLocal() as db:
    db.execute(text('SET SESSION innodb_lock_wait_timeout=2'));data=payload('111',5,meta['may']);data['price']=999
    try:upsert_url_import_rows(db,[data],{'data_year','data_month'});db.commit()
    except OperationalError:db.rollback();return True
    return False
  with ThreadPoolExecutor(max_workers=1) as pool:assert pool.submit(contend).result(timeout=12)
  holder.rollback()
 with SessionLocal() as db:assert float(get(db,'111',202605).price)==before
 passed('real two-transaction MySQL lock timeout rolls back the monthly upsert')
 try:command.downgrade(Config('/app/alembic.ini'),'p91a1b2c3d4e5')
 except RuntimeError as e:assert '禁止降级' in str(e)
 else:raise AssertionError('Lossy downgrade was allowed')
 with engine.connect() as c:assert c.execute(text('SELECT version_num FROM alembic_version')).scalar()=='p92a1b2c3d4e5'
 passed('actual MySQL refuses lossy downgrade while multiple month versions exist')
elif phase=='worker':
 def run(name,expected):
  with SessionLocal() as db:
   job=db.get(CleanJobRecord,meta['jobs'][name]);task=enqueue_clean_job(db,job,mode='full');rid=task.id;db.commit()
  for _ in range(240):
   with SessionLocal() as db:
    state=db.get(CleanTaskRun,rid).state
    if state=='failed':raise AssertionError(db.get(CleanJobRecord,meta['jobs'][name]).error_msg)
   if state=='done':match(meta['jobs'][name],expected);return
   time.sleep(.25)
  raise TimeoutError('Actual worker task did not finish')
 for name,key in [('september','august'),('june','may'),('september','august')]:run(name,meta[key])
 run('fallback',meta['may'])
 with SessionLocal() as db:upsert_url_import_rows(db,[payload('222',10,meta['august'])],{'data_year','data_month'});db.commit()
 run('fallback',meta['august']);status(False,'222',202610);run('fallback',None);status(True);run('fallback',meta['may']);status(None);run('fallback',None)
 with SessionLocal() as db:db.delete(get(db,'222',202610));db.commit()
 run('fallback',meta['may']);passed('one persistent actual worker consumes nine tasks and sees API-side monthly changes live')
elif phase=='reupgrade':
 with engine.connect() as c:before=[tuple(r) for r in c.execute(text('SELECT id,is_enabled,enablement_auto,data_year,data_month FROM item_url_mappings ORDER BY id'))]
 command.downgrade(Config('/app/alembic.ini'),'p91a1b2c3d4e5')
 assert 'data_period' not in {c['name'] for c in inspect(engine).get_columns('item_url_mappings')}
 command.upgrade(Config('/app/alembic.ini'),'p92a1b2c3d4e5')
 with engine.connect() as c:assert [tuple(r) for r in c.execute(text('SELECT id,is_enabled,enablement_auto,data_year,data_month FROM item_url_mappings ORDER BY id'))]==before
 passed('independent single-version MySQL downgrade/re-upgrade preserves all old records')
else:raise ValueError(phase)
Path('/qa/mysql-'+phase+'-results.json').write_text(json.dumps({'all_passed':True,'checks':checks},ensure_ascii=False,indent=2))
