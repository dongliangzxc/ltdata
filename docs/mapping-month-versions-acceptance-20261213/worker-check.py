"""One real isolated worker process: out-of-order months and live API-side edits."""
import os,sys,json,time,subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_OUTPUT_DIR']);meta=json.loads((OUT/'environment.json').read_text());runtime=Path(meta['runtime'])
assert runtime.name.startswith('luotu-mapping-month-qa-'), 'Only the disposable acceptance database is allowed'
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),CLEAN_BACKGROUND_ENABLED='true',LLM_ENABLED='false',TRANSLATION_ENABLED='false',PYTHONPATH=str(ROOT/'backend'))
sys.path.insert(0,str(ROOT/'backend'))
from app.models.database import SessionLocal
from app.models.schemas import CleanJobRecord,CleanTaskRun,ItemUrlMapping,MatchResult
from app.services.clean_task_queue import enqueue_clean_job
checks=[]
def run_job(name,expected_model):
 job_id=meta['version_jobs'][name]
 with SessionLocal() as db:
  job=db.get(CleanJobRecord,job_id);run=enqueue_clean_job(db,job,mode='full');run_id=run.id;db.commit()
 for _ in range(240):
  with SessionLocal() as db:
   state=db.get(CleanTaskRun,run_id).state
   if state=='failed':raise AssertionError(db.get(CleanJobRecord,job_id).error_msg)
   if state=='done':
    rows=db.query(MatchResult).filter_by(clean_job_id=job_id).all();assert len(rows)==1
    assert (rows[0].match_status,rows[0].model_id)==(('url_matched',expected_model) if expected_model else ('pending',None)),(name,rows[0].match_status,rows[0].model_id,expected_model)
    checks.append({'job':name,'model_id':expected_model,'state':state});print('PASS worker',name,expected_model,flush=True);return
  time.sleep(.25)
 raise TimeoutError('Worker did not complete queued task')
with (OUT/'worker.log').open('w') as log:
 worker=subprocess.Popen([sys.executable,'-c','from app.services import rawdata_cache;print("QA_CONTEXT_CACHE_ENABLED",rawdata_cache._enabled,flush=True);from app.workers.clean_worker import main;main()'],cwd=ROOT/'backend',stdout=log,stderr=subprocess.STDOUT,env=os.environ.copy())
 try:
  for name,model in [('september','august'),('june','may'),('september','august')]:run_job(name,meta['version_models'][model])
  run_job('fallback',meta['version_models']['may'])
  with SessionLocal() as db:
   db.add(ItemUrlMapping(platform='jd',item_id='19510',model_id=meta['version_models']['august'],brand_code='AUDIT',category_code='headphone',data_year=2026,data_month=10));db.commit()
  run_job('fallback',meta['version_models']['august'])
  with SessionLocal() as db:
   prior=db.query(ItemUrlMapping).filter_by(item_id='19510',data_period=202610).one();prior.is_enabled=0;prior.enablement_auto=0;db.commit()
  run_job('fallback',None)
  with SessionLocal() as db:
   undated=db.query(ItemUrlMapping).filter_by(item_id='19510',data_period=0).one();undated.enablement_auto=0;db.commit()
  run_job('fallback',meta['version_models']['may'])
  with SessionLocal() as db:
   undated=db.query(ItemUrlMapping).filter_by(item_id='19510',data_period=0).one();undated.enablement_auto=1;db.commit()
  run_job('fallback',None)
  with SessionLocal() as db:db.query(ItemUrlMapping).filter_by(item_id='19510',data_period=202610).delete();db.commit()
  run_job('fallback',meta['version_models']['may'])
 finally:
  worker.terminate()
  try:worker.wait(timeout=15)
  except subprocess.TimeoutExpired:worker.kill();worker.wait()
assert 'QA_CONTEXT_CACHE_ENABLED True' in (OUT/'worker.log').read_text()
(OUT/'worker-results.json').write_text(json.dumps({'all_passed':True,'real_worker_process':True,'checks':checks},ensure_ascii=False,indent=2))
