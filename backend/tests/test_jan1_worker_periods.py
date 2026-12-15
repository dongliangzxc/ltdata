"""Real queued cleaner retains annual, legacy and monthly periods independently."""
from app.models.schemas import (Category,UploadFileRecord,RawDataRecord,DispatchBatch,DispatchItem,
    CleanedDataRecord,CleanJobRecord,CleanTaskRun,ModelRecord,MatchRule)
from app.services.clean_task_snapshot import upsert_monthly_task_snapshot
from app.services.clean_task_queue import enqueue_clean_job,execute_next_run


class SameSessionProgress:
    """SQLite adapter: keep progress in the worker transaction, not a second writer."""
    def __init__(self,*args):pass
    def __call__(self,*args,**kwargs):pass


def test_real_queued_worker_keeps_year_weeks_and_other_periods(db):
    from app.models.analytics_db import AnalyticsBase, analytics_engine
    AnalyticsBase.metadata.create_all(analytics_engine)
    db.add(Category(code='headphone',name='耳机'))
    model=ModelRecord(brand_code='JAN1',brand_name='JAN1',model_code='JAN1',category_code='headphone')
    db.add(model);db.flush();db.add(MatchRule(keyword='元旦周验收',model_id=model.id,match_type='contains',priority=1,is_active=1))
    file=UploadFileRecord(filename='worker-weeks.xlsx',platform='jd',status='done');db.add(file);db.flush()
    batch=DispatchBatch(file_id=file.id,status='done');db.add(batch);db.flush()
    periods=[0,2,202701,202702]
    for i,w in enumerate(periods,1):
        raw=RawDataRecord(file_id=file.id,platform='jd',month=202612,week_of_month=w,week=str(w) if w else None,item_id='SAME',item_name='元旦周验收耳机',sales_qty=i,sales_amount=i*10,price=10)
        db.add(raw);db.flush();db.add(DispatchItem(batch_id=batch.id,raw_data_id=raw.id,category_code='headphone'))
    db.commit();ids=[]
    for w in periods:
        job,n,_,_=upsert_monthly_task_snapshot(db,category_code='headphone',platform='jd',month=202612,week=w,rules={'dedup':True})
        assert n==1;ids.append(job.id);enqueue_clean_job(db,job);db.commit()
    for _ in periods:assert execute_next_run(db,progress_factory=SameSessionProgress)
    assert not execute_next_run(db,progress_factory=SameSessionProgress)
    db.expire_all()
    assert sorted((r.week_of_month,r.sales_qty) for r in db.query(CleanedDataRecord))==list(zip(periods,range(1,5)))
    assert all(db.get(CleanJobRecord,j).status=='reviewing' for j in ids)
    assert [r.state for r in db.query(CleanTaskRun).order_by(CleanTaskRun.id)]==['done']*4
    assert all(db.get(CleanJobRecord,j).week_of_month==w for j,w in zip(ids,periods))
