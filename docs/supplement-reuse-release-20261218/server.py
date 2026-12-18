"""Local only. Reuse the project's SQLite integration harness and serve this run's build."""
import os,sys,tempfile,json,socket,threading,time
from pathlib import Path
out=Path(__file__).resolve().parent
os.environ['QA_OUTPUT_DIR']=str(out)
src=(out.parents[1]/'docs/sales-amount-sort-acceptance-20261214/server.py').read_text()
exec(src[:src.index("ids={'rows'")].replace("CLEAN_BACKGROUND_ENABLED='false'","CLEAN_BACKGROUND_ENABLED='true'"))
from app.services.clean_task_queue import execute_next_run,clean_execution_lock
ids={}
with SessionLocal() as db:
    for name,admin,perms,cats in [('qa_admin',1,['processing_workbench','data_management'],[]),('qa_work',0,['processing_workbench'],['projector']),('qa_other',0,['processing_workbench','data_management'],['tablet']),('qa_data',0,['data_management'],['projector'])]:
        db.add(User(username=name,name=name,is_admin=admin,is_active=1,permissions=perms,category_permissions=cats,hashed_password=security.hash_password('TestLocal301!')))
    db.add_all([Category(code='projector',name='智能投影'),Category(code='tablet',name='平板'),Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1)])
    db.add(UploadFileRecord(id=1,filename='qa.xlsx',status='done',platform='TMALL',row_count=5,country_code='CN',month_range='202610'))
    db.add(CleanJobRecord(id=301,task_name='智能投影 / tmall / 202610',file_ids=[1],category_code='projector',dispatch_category_code='projector',platform='tmall',row_in=1,row_out=1,row_filtered=0,row_duplicated=0,status='reviewing',source_scope={'months':[202610],'dispatch_batch_ids':[1],'platforms':['tmall'],'file_ids':[1]},rules={'dedup':True}))
    db.add(DispatchBatch(id=1,file_id=1,status='done',total_rows=5,dispatched_rows=2,unmatched_rows=3))
    for i in range(1,6):
        db.add(RawDataRecord(id=i,file_id=1,item_id=f'QA000{i}',country_code='CN',month=202610,platform='tmall',item_name=f'原始标题{i}',price=59,sales_qty=1,sales_amount=59))
    for i in [1,4]: db.add(DispatchItem(batch_id=1,raw_data_id=i,category_code='projector'))
    db.add(CleanJobItemRecord(clean_job_id=301,raw_data_id=1,category_code='projector',dispatch_batch_id=1,platform='tmall'))
    db.add(CleanedDataRecord(clean_job_id=301,raw_data_id=1,item_id='QA0001',month=202610,platform='tmall',item_name='原始标题1'))
    db.add(MatchResult(clean_job_id=301,raw_data_id=1,match_status='confirmed',matched_by='manual'))
    db.commit()
def worker():
    while True:
        time.sleep(.35)
        with clean_execution_lock() as lock, SessionLocal() as db:
            if lock is not None: execute_next_run(db)
threading.Thread(target=worker,daemon=True).start()
exec(src[src.index("DIST=Path("):].replace("关闭外部LLM、翻译、worker和统计预热","关闭外部LLM、翻译和统计预热，进程内调用真实队列"))
