"""Real worker process, disposable DB; full/incremental filtering and task isolation."""
import os,sys,tempfile,subprocess,time,json
from pathlib import Path
OUT=Path(os.environ['QA_RELEASE_DIR']);ROOT=Path(__file__).resolve().parents[2]
API=OUT/'test-candidate';WORKER=OUT/'test-worker'
runtime=Path(tempfile.mkdtemp(prefix='sales-worker-qa-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),CLEAN_BACKGROUND_ENABLED='true',LLM_ENABLED='false',TRANSLATION_ENABLED='false',OPENCODE_API_KEY='',SECRET_KEY='sales-worker-disposable')
sys.path.insert(0,str(API))
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import Category,UploadFileRecord,RawDataRecord,CleanJobRecord,CleanJobItemRecord,InterventionRule,FilteredItem,CleanedDataRecord,CleanTaskRun,MatchResult
from app.services.clean_task_queue import enqueue_clean_job
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.connect() as c:c.exec_driver_sql('PRAGMA journal_mode=WAL')
checks=[]
def check(name,ok):
    checks.append({'name':name,'passed':bool(ok)})
    assert ok,name
def raw(db,upload,job,title,qty):
    r=RawDataRecord(file_id=upload.id,platform='jd',month=202612,item_id=title,item_name=title,sales_qty=qty,price=100,sales_amount=100 if qty else 0)
    db.add(r);db.flush();s=CleanJobItemRecord(clean_job_id=job.id,raw_data_id=r.id,category_code=job.category_code,platform='jd');db.add(s);db.flush();return r,s
with SessionLocal() as db:
    db.add_all([Category(code='paper',name='电子纸'),Category(code='other',name='其他')]);db.add(InterventionRule(name='零销量',category_code='paper',action='filter',priority=1,conditions={'sales_qty':{'op':'eq','value':0}}))
    jobs=[]
    for cat in ['paper','other']:
        up=UploadFileRecord(filename=cat+'.csv',platform='jd',status='done');db.add(up);db.flush()
        job=CleanJobRecord(file_ids=[up.id],category_code=cat,dispatch_category_code=cat,platform='jd',status='reviewing',rules={'dedup':True},row_in=4);db.add(job);db.flush()
        rows=[raw(db,up,job,cat+str(i),q)[0] for i,q in enumerate([0,1,None,2])]
        enqueue_clean_job(db,job);jobs.append((job.id,up.id,[r.id for r in rows]))
    db.commit();before=[tuple(r) for r in db.query(RawDataRecord.id,RawDataRecord.sales_qty,RawDataRecord.sales_amount,RawDataRecord.price).order_by(RawDataRecord.id)]
def finished(job_id):
    deadline=time.monotonic()+60
    while time.monotonic()<deadline:
        with SessionLocal() as db:
            r=db.query(CleanTaskRun).filter_by(clean_job_id=job_id).one()
            if r.state=='failed':raise AssertionError(db.get(CleanJobRecord,job_id).error_msg)
            if r.state=='done':return
        time.sleep(.1)
    raise TimeoutError('worker did not finish')
worker=None
try:
    with (OUT/'worker-smoke.log').open('w') as log:
        env={**os.environ,'PYTHONPATH':str(WORKER),'PYTHONWARNINGS':'ignore::DeprecationWarning'}
        worker=subprocess.Popen([sys.executable,'-m','app.workers.clean_worker'],cwd=WORKER,env=env,stdout=log,stderr=subprocess.STDOUT)
        for job_id,_,_ in jobs:finished(job_id)
        with SessionLocal() as db:
            main,other=jobs[0][0],jobs[1][0]
            check('真实worker全量任务完成',db.get(CleanJobRecord,main).status=='reviewing')
            check('只过滤真实零销量',[(r.raw_data_id,r.is_recovered) for r in db.query(FilteredItem).filter_by(clean_job_id=main)]==[(jobs[0][2][0],0)])
            check('正销量与空值保留',{r.raw_data_id for r in db.query(CleanedDataRecord).filter_by(clean_job_id=main)}==set(jobs[0][2][1:]))
            check('全量任务计数',(db.get(CleanJobRecord,main).row_out,db.get(CleanJobRecord,main).row_filtered)==(3,1))
            check('保留商品有匹配结果',db.query(MatchResult).filter_by(clean_job_id=main).count()==3)
            check('其他品类任务不应用销量规则',db.query(CleanedDataRecord).filter_by(clean_job_id=other).count()==4 and db.query(FilteredItem).filter_by(clean_job_id=other).count()==0)
            check('原始字段不变',[tuple(r) for r in db.query(RawDataRecord.id,RawDataRecord.sales_qty,RawDataRecord.sales_amount,RawDataRecord.price).order_by(RawDataRecord.id)]==before)
            saved=db.query(CleanedDataRecord).filter_by(clean_job_id=main,raw_data_id=jobs[0][2][1]).one();saved.corrected_sales_qty=0
            job=db.get(CleanJobRecord,main);up=db.get(UploadFileRecord,jobs[0][1]);added=[raw(db,up,job,'APPEND'+str(i),q) for i,q in enumerate([0,1])]
            enqueue_clean_job(db,job,mode='incremental',snapshot_start_id=added[0][1].id,snapshot_end_id=added[1][1].id,input_count=2);new_ids=[r.id for r,s in added];db.commit()
        finished(main)
        with SessionLocal() as db:
            check('增量零销量存档',{r.raw_data_id for r in db.query(FilteredItem).filter_by(clean_job_id=main,is_recovered=0)}=={jobs[0][2][0],new_ids[0]})
            check('增量正销量进入复核',db.query(MatchResult).filter_by(clean_job_id=main,raw_data_id=new_ids[1]).count()==1)
            check('增量保留既有修正销量',db.query(CleanedDataRecord).filter_by(clean_job_id=main,raw_data_id=jobs[0][2][1]).one().corrected_sales_qty==0)
            check('增量后的任务计数',(db.get(CleanJobRecord,main).row_in,db.get(CleanJobRecord,main).row_out,db.get(CleanJobRecord,main).row_filtered)==(6,4,2))
            check('跨任务计数未变化',(db.get(CleanJobRecord,other).row_out,db.get(CleanJobRecord,other).row_filtered)==(4,0))
            # Simulate a committed API edit while this same worker remains warm.
            rule=db.query(InterventionRule).filter_by(category_code='paper').one()
            rule.conditions={'sales_qty':{'op':'eq','value':1}}
            up=UploadFileRecord(filename='changed.csv',platform='jd',status='done');db.add(up);db.flush()
            job=CleanJobRecord(file_ids=[up.id],category_code='paper',dispatch_category_code='paper',platform='jd',status='reviewing',rules={'dedup':True},row_in=3);db.add(job);db.flush()
            changed_rows=[raw(db,up,job,'CHANGED'+str(i),q)[0] for i,q in enumerate([0,1,None])]
            changed_job=job.id;changed_ids=[r.id for r in changed_rows];enqueue_clean_job(db,job);db.commit()
        finished(changed_job)
        with SessionLocal() as db:
            check('同一预热worker立即读取已修改销量条件',{r.raw_data_id for r in db.query(FilteredItem).filter_by(clean_job_id=changed_job)}=={changed_ids[1]})
            check('修改规则不自动重算已完成任务',(db.get(CleanJobRecord,main).row_out,db.get(CleanJobRecord,main).row_filtered)==(4,2))
            rule=db.query(InterventionRule).filter_by(category_code='paper').one();rule.is_active=0
            up=UploadFileRecord(filename='disabled.csv',platform='jd',status='done');db.add(up);db.flush()
            job=CleanJobRecord(file_ids=[up.id],category_code='paper',dispatch_category_code='paper',platform='jd',status='reviewing',rules={'dedup':True},row_in=2);db.add(job);db.flush()
            for i,q in enumerate([0,1]):raw(db,up,job,'DISABLED'+str(i),q)
            disabled_job=job.id;enqueue_clean_job(db,job);db.commit()
        finished(disabled_job)
        with SessionLocal() as db:
            check('同一预热worker立即读取停用状态',(db.get(CleanJobRecord,disabled_job).row_out,db.get(CleanJobRecord,disabled_job).row_filtered)==(2,0))
finally:
    if worker is not None:
        worker.terminate()
        try:worker.wait(timeout=10)
        except subprocess.TimeoutExpired:worker.kill();worker.wait()
    (OUT/'worker-results.json').write_text(json.dumps({'checks':checks,'passed':sum(c['passed'] for c in checks),'runtime':str(runtime)},ensure_ascii=False,indent=2))
print(len(checks),'real worker checks passed')
