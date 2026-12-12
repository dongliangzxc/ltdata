"""Real MySQL policy, imports, rollback and live worker-cycle checks."""
import json,sys,time
from pathlib import Path
from types import SimpleNamespace
from concurrent.futures import ThreadPoolExecutor
from sqlalchemy import text,inspect
from sqlalchemy.exc import OperationalError
from fastapi import HTTPException
from app.models.database import engine,SessionLocal
from app.models.schemas import ItemUrlMapping,MatchResult,RawDataRecord,CleanJobRecord,CleanTaskRun
from app.api.url_mapping_api import bulk_set_url_mapping_status,UrlMappingBulkStatusPayload
from app.services import matcher,rawdata_cache
from app.services.url_mapping_enablement import is_mapping_enabled
from app.services.url_mapping_importer import upsert_url_import_rows
meta=json.loads(Path('/qa/mysql-baseline.json').read_text());admin=SimpleNamespace(is_admin=1,category_permissions=[]);checks=[]
def passed(name):checks.append(name);print('PASS',name,flush=True)
def set_status(value,ids=None):
 with SessionLocal() as db:
  if ids is None:ids=[db.query(ItemUrlMapping.id).filter_by(item_id='111').scalar()]
  return bulk_set_url_mapping_status(UrlMappingBulkStatusPayload(category_code='headphone',processing_month=202611,include_ids=ids,is_enabled=value),db,admin)
def statuses(job):
 with SessionLocal() as db:return [(month,status) for month,status in db.query(RawDataRecord.month,MatchResult.match_status).join(MatchResult,MatchResult.raw_data_id==RawDataRecord.id).filter(MatchResult.clean_job_id==job).order_by(RawDataRecord.month)]
phase=sys.argv[1]
if phase=='policy':
 with engine.connect() as c:
  assert c.execute(text('SELECT version_num FROM alembic_version')).scalar()=='p91a1b2c3d4e5'
  rows=[{k:str(v) if v is not None else None for k,v in dict(r._mapping).items() if k!='enablement_auto'} for r in c.execute(text('SELECT * FROM item_url_mappings ORDER BY id'))]
  expected=[{k:str(v) if v is not None else None for k,v in r.items()} for r in meta['old_mappings']]
  assert rows==expected,(rows,expected)
  assert c.execute(text('SELECT is_enabled,enablement_auto FROM item_url_mappings ORDER BY id')).all()==[(1,1),(1,1),(1,1),(1,1),(0,0)]
 passed('p89→p91 preserves old fields and manual disables')
 with SessionLocal() as db:
  for name,job in meta['jobs'].items():matcher.run_match(db,job)
 assert statuses(meta['jobs']['november'])==[(202611,'url_matched')]
 assert statuses(meta['jobs']['december'])==[(202612,'pending')]
 assert statuses(meta['jobs']['mixed'])==[(202611,'url_matched'),(202612,'pending')]
 assert statuses(meta['jobs']['weekly'])==[(202611,'url_matched')]
 passed('month, cross-task, mixed-month and legacy-week matching')
 with SessionLocal() as db:
  results=db.query(MatchResult).filter(MatchResult.clean_job_id.in_([meta['jobs']['november'],meta['jobs']['december']])).all()
  for result in results:matcher.run_match_for_result(db,result.id)
 assert statuses(meta['jobs']['november'])==[(202611,'url_matched')] and statuses(meta['jobs']['december'])==[(202612,'pending')]
 passed('single-result matching uses its actual business month')
 assert set_status(True)['updated']==1
 with SessionLocal() as db:matcher.run_match(db,meta['jobs']['december'])
 assert statuses(meta['jobs']['december'])==[(202612,'url_matched')]
 assert set_status(None)['updated']==1
 assert set_status(False)['updated']==1
 with SessionLocal() as db:matcher.run_match(db,meta['jobs']['november'])
 assert statuses(meta['jobs']['november'])==[(202611,'pending')]
 set_status(None)
 passed('manual enable/disable, persistent override and restore-auto')
 with SessionLocal() as db:
  undated=db.query(ItemUrlMapping).filter_by(item_id='114').one();assert not is_mapping_enabled(undated,202611)
  brand=ItemUrlMapping(platform='jd',item_id='brand-only',brand_code='AUDIT',category_code='headphone',data_year=2026,data_month=10);db.add(brand);db.commit()
  assert brand.enablement_auto==1
  assert matcher._build_url_maps(db,{meta['model']},[('jd','brand-only')],202611)[1]=={('jd','brand-only'):'AUDIT'}
  db.commit();assert matcher._build_url_maps(db,{meta['model']},[('jd','brand-only')],202612)==({}, {})
 passed('new links auto by default; undated and brand hints obey month policy')
 set_status(True)
 with SessionLocal() as db:
  row=dict(platform='jd',item_id='111',item_url='https://item.jd.com/111.html',brand_code='AUDIT',model_id=meta['model'],category_code='headphone',source='url_import',price=None,data_year=2026,data_month=9)
  upsert_url_import_rows(db,[row],{'data_year','data_month'});db.commit();saved=db.query(ItemUrlMapping).filter_by(item_id='111').one()
  assert saved.enablement_auto==0 and saved.data_month==9 and is_mapping_enabled(saved,202612)
  saved.data_month=10;db.commit()
 set_status(None)
 passed('duplicate MySQL upsert preserves manual mode and updates business month')
 with SessionLocal() as db:
  before=[(r.id,r.is_enabled,r.enablement_auto) for r in db.query(ItemUrlMapping)]
  try:bulk_set_url_mapping_status(UrlMappingBulkStatusPayload(category_code='camera',is_enabled=False),db,SimpleNamespace(is_admin=0,category_permissions=['headphone']))
  except HTTPException as e:assert e.status_code==403
  else:raise AssertionError('Expected category rejection')
  assert [(r.id,r.is_enabled,r.enablement_auto) for r in db.query(ItemUrlMapping)]==before
  try:bulk_set_url_mapping_status(UrlMappingBulkStatusPayload(category_code='headphone',expected_count=900,is_enabled=False),db,admin)
  except HTTPException as e:assert e.status_code==409;db.rollback()
  else:raise AssertionError('Expected count conflict')
 passed('permission and optimistic-count conflicts never mutate rows')
 with SessionLocal() as holder:
  row=holder.query(ItemUrlMapping).filter_by(item_id='111').with_for_update().one();before=(row.enablement_auto,row.is_enabled)
  def contend():
   with SessionLocal() as db:
    db.execute(text('SET SESSION innodb_lock_wait_timeout=2'))
    try:bulk_set_url_mapping_status(UrlMappingBulkStatusPayload(category_code='headphone',include_ids=[row.id],is_enabled=False),db,admin)
    except OperationalError:db.rollback();return True
    raise AssertionError('Expected real MySQL row-lock wait timeout')
  with ThreadPoolExecutor(max_workers=1) as pool:assert pool.submit(contend).result(timeout=12)
  holder.rollback()
 with SessionLocal() as db:
  row=db.query(ItemUrlMapping).filter_by(item_id='111').one();assert (row.enablement_auto,row.is_enabled)==before
 passed('real second-transaction lock failure rolls back cleanly')
elif phase=='worker':
 expected=[[(202611,'url_matched'),(202612,'pending')],[(202611,'url_matched'),(202612,'url_matched')],[(202611,'pending'),(202612,'pending')],[(202611,'url_matched'),(202612,'pending')]]
 for mode,wanted in zip([None,True,False,None],expected):
  set_status(mode)
  with SessionLocal() as db:
   job=db.get(CleanJobRecord,meta['jobs']['mixed']);job.status='queued'
   run=db.query(CleanTaskRun).filter_by(clean_job_id=job.id).first()
   if run is None:db.add(CleanTaskRun(clean_job_id=job.id,state='queued',mode='full'))
   else:run.state='queued';run.worker_token=None;run.started_at=run.finished_at=None
   db.commit()
  for _ in range(180):
   with SessionLocal() as db:
    run=db.query(CleanTaskRun).filter_by(clean_job_id=meta['jobs']['mixed']).one();state=run.state
    if state=='failed':raise AssertionError(db.get(CleanJobRecord,meta['jobs']['mixed']).error_msg)
   if state=='done':break
   time.sleep(.25)
  else:raise TimeoutError('Actual worker did not finish')
  assert statuses(meta['jobs']['mixed'])==wanted,(mode,statuses(meta['jobs']['mixed']),wanted)
 passed('one persistent real worker daemon consumes four full jobs and sees cross-process state changes')
elif phase=='reupgrade':
 from alembic.config import Config
 from alembic import command
 with engine.connect() as c:before=c.execute(text('SELECT COUNT(*),SUM(is_enabled),SUM(data_year*100+COALESCE(data_month,0)) FROM item_url_mappings')).one()
 command.downgrade(Config('/app/alembic.ini'),'p89a1b2c3d4e5')
 with engine.connect() as c:
  assert 'enablement_auto' not in {x['name'] for x in inspect(c).get_columns('item_url_mappings')}
  assert c.execute(text('SELECT COUNT(*),SUM(is_enabled),SUM(data_year*100+COALESCE(data_month,0)) FROM item_url_mappings')).one()==before
 command.upgrade(Config('/app/alembic.ini'),'p91a1b2c3d4e5')
 passed('isolated downgrade/re-upgrade preserves pre-existing mapping rows')
else:raise ValueError(phase)
Path('/qa/mysql-'+phase+'-results.json').write_text(json.dumps({'checks':checks,'all_passed':True},ensure_ascii=False,indent=2))
