"""Run only in a disposable MySQL container, using exact API/worker source copies."""
import importlib.util,json,os,sys
from pathlib import Path
from sqlalchemy import create_engine,text,inspect
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from alembic.migration import MigrationContext
from alembic.operations import Operations
from app.core.config import settings
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine,AnalyticsSession,PublishedItem
from app.models.schemas import (Category,ModelRecord,MatchRule,RawDataRecord,UploadFileRecord,DispatchBatch,DispatchItem,CleanJobRecord,CleanedDataRecord,CleanTaskRun)
from app.services.data_period import normalize_week
from app.services.clean_task_snapshot import upsert_monthly_task_snapshot
from app.services.clean_task_queue import enqueue_clean_job,execute_next_run,clean_execution_lock
from app.services.publisher import run_publish

url=make_url(settings.DATABASE_URL);aurl=make_url(settings.ANALYTICS_DATABASE_URL)
assert url.host=='127.0.0.1' and aurl.host=='127.0.0.1'
assert url.database.startswith('jan1_qa_') and aurl.database.startswith('jan1_qa_')
admin=create_engine(url.set(database='mysql'))
with admin.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
 for name in [url.database,aurl.database]:c.execute(text(f'CREATE DATABASE IF NOT EXISTS `{name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci'))
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
# Reproduce physical production columns while retaining exact current models/indexes.
for e,tables in [(engine,['raw_data','cleaned_data','clean_jobs']),(analytics_engine,['published_items'])]:
 with e.connect().execution_options(isolation_level='AUTOCOMMIT') as c:
  for table in tables:c.execute(text(f'ALTER TABLE `{table}` MODIFY week_of_month SMALLINT NOT NULL DEFAULT 0'))
with SessionLocal() as db:
 db.add(Category(code='headphone',name='耳机'))
 model=ModelRecord(brand_code='JAN1',brand_name='JAN1',model_code='JAN1',category_code='headphone');db.add(model);db.flush()
 db.add(MatchRule(keyword='元旦周验收',model_id=model.id,match_type='contains',priority=1,is_active=1))
 file=UploadFileRecord(filename='mysql-calendar.xlsx',platform='jd',status='done');db.add(file);db.flush()
 batch=DispatchBatch(file_id=file.id,status='done');db.add(batch);db.flush();fid,bid=file.id,batch.id
 for i,w in enumerate([0,2],1):
  row=RawDataRecord(file_id=fid,platform='jd',country_code='CN',month=202612,week_of_month=w,week=str(w) if w else None,item_id='SAME',item_name='元旦周验收耳机',sales_qty=i,sales_amount=i*10,price=10)
  db.add(row);db.flush();db.add(DispatchItem(batch_id=bid,raw_data_id=row.id,category_code='headphone'))
 db.commit()
with engine.connect() as c:
 spec=importlib.util.spec_from_file_location('calendar_migration','/qa/migration.py');m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);m.op=Operations(MigrationContext.configure(c))
 old=list(c.execute(text('SELECT id,month,week_of_month,sales_qty FROM raw_data ORDER BY id')))
 before={t:inspect(c).get_indexes(t) for t in ['raw_data','cleaned_data','clean_jobs']}
 m.upgrade();m.upgrade()
 assert list(c.execute(text('SELECT id,month,week_of_month,sales_qty FROM raw_data ORDER BY id')))==old
 assert {t:inspect(c).get_indexes(t) for t in before}==before
 m.downgrade();m.upgrade();c.commit()
 assert all('INT' in str(next(x['type'] for x in inspect(c).get_columns(t) if x['name']=='week_of_month')) for t in before)
assert normalize_week('2026/12/28')==202701 and normalize_week('2027/1/4')==202702
with SessionLocal() as db:
 for i,w in enumerate([202701,202702],3):
  row=RawDataRecord(file_id=fid,platform='jd',country_code='CN',month=202612,week_of_month=w,week=f'{w//100}W{w%100:02d}',item_id='SAME',item_name='元旦周验收耳机',sales_qty=i,sales_amount=i*10,price=10)
  db.add(row);db.flush();db.add(DispatchItem(batch_id=bid,raw_data_id=row.id,category_code='headphone'))
 db.commit();jobs=[]
 for w in [0,2,202701,202702]:
  job,n,_,_=upsert_monthly_task_snapshot(db,category_code='headphone',platform='jd',month=202612,week=w,rules={'dedup':True});assert n==1
  enqueue_clean_job(db,job);db.commit();jobs.append(job.id)
with clean_execution_lock(engine) as connection:
 assert connection is not None
 with Session(connection,expire_on_commit=False) as db:
  for _ in range(4):assert execute_next_run(db)
  assert not execute_next_run(db)
with SessionLocal() as db,AnalyticsSession() as analytics:
 assert [(r.week_of_month,r.sales_qty) for r in db.query(CleanedDataRecord).order_by(CleanedDataRecord.week_of_month)]==[(0,1),(2,2),(202701,3),(202702,4)]
 assert all(db.get(CleanJobRecord,j).status=='reviewing' for j in jobs)
 assert [r.state for r in db.query(CleanTaskRun).order_by(CleanTaskRun.id)]==['done']*4
 for j in jobs:assert run_publish(db,analytics,j)['published_count']==1
 assert [(p.week_of_month,p.sales_qty) for p in analytics.query(PublishedItem).order_by(PublishedItem.week_of_month)]==[(0,1),(2,2),(202701,3),(202702,4)]
with engine.connect() as c:
 m.op=Operations(MigrationContext.configure(c))
 try:m.downgrade()
 except RuntimeError:pass
 else:raise AssertionError('annual keys must block lossy downgrade')
 assert c.execute(text('SELECT COUNT(*) FROM raw_data WHERE week_of_month=202701')).scalar()==1
print(json.dumps({'migration':'passed','repeat_upgrade':'passed','legacy_values_and_indexes':'preserved','safe_downgrade':'passed','annual_downgrade_guard':'passed','real_mysql_queue_clean_match_publish':'passed','periods':[0,2,202701,202702],'rows_each':4,'version':engine.connect().execute(text('SELECT VERSION()')).scalar()}))
