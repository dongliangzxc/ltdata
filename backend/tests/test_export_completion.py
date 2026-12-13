"""Finished-data exports cannot bypass review or use legacy unfinished files."""
import pytest
from fastapi import HTTPException
from openpyxl import Workbook
from app.api import export as api
from app.core.config import settings
from app.models.schemas import CleanJobRecord, MatchResult, ModelRecord, ExportJob, CleanTaskRun
from app.services.export_completion import ensure_export_tasks_complete
from tests.test_export_api import db, client, disable_export_thread


def task(db, status='reviewing', category='headphone', week=0):
    job = CleanJobRecord(status=status, category_code=category, platform='jd', week_of_month=week,
                         source_scope={'months':[202612]})
    db.add(job); db.commit()
    return job


def row(db, job, status, identified=1, model=True):
    m = ModelRecord(category_code=job.category_code, model_code='DONE', brand_code='AUDIT')
    db.add(m); db.flush()
    mr = MatchResult(clean_job_id=job.id, raw_data_id=100000+job.id, match_status=status,
                     brand_identified=identified, model_id=m.id if model else None)
    db.add(mr); db.commit()
    return mr


@pytest.mark.parametrize('status,identified', [('pending',0),('pending',1),('text_only',1),('disputed',1),('model_pending',1),('attrs_pending',1),('invalid_model',1)])
def test_each_unfinished_queue_blocks_before_job_creation(client, db, status, identified):
    job=task(db); row(db,job,status,identified)
    r=client.post('/api/export',json={'clean_job_id':job.id})
    assert r.status_code==409 and '全部清空' in r.json()['detail']
    assert db.query(ExportJob).count()==0


@pytest.mark.parametrize('status',['queued','created','cleaning','matching','processing','failed','error','archived'])
def test_unfinished_job_state_blocks(client, db, status):
    job=task(db,status)
    assert client.post('/api/export',json={'clean_job_id':job.id}).status_code==409


@pytest.mark.parametrize('status',['url_matched','matched','confirmed','ai_confirmed'])
def test_invalid_model_blocks_even_ready_status(client, db, status):
    job=task(db); mr=row(db,job,status,model=False)
    assert client.post('/api/export',json={'clean_job_id':job.id}).status_code==409
    mr.model_id=999999;db.commit()
    assert client.post('/api/export',json={'clean_job_id':job.id}).status_code==409


def test_completed_terminal_states_and_cross_task_isolation(client,db):
    job=task(db,'published')
    for status in ['url_matched','matched','confirmed','ai_confirmed','excluded','ignored']:
        row(db,job,status,model=status not in ('excluded','ignored'))
    other=task(db);row(db,other,'attrs_pending')
    assert client.post('/api/export',json={'clean_job_id':job.id}).status_code==200


def test_filter_export_checks_every_task_and_week_isolation(client, db):
    done=task(db);row(db,done,'confirmed')
    unfinished=task(db);r=row(db,unfinished,'pending')
    payload={'months':[202612],'category_code':'headphone','platforms':['jd']}
    assert client.post('/api/export',json=payload).status_code==409
    r.match_status='excluded';db.commit()
    weekly=task(db,week=3);row(db,weekly,'attrs_pending')
    assert client.post('/api/export',json=payload).status_code==200
    assert client.post('/api/export',json={**payload,'period_type':'week','weeks':[3]}).status_code==409
    unfinished.status='processing';db.commit()
    assert client.post('/api/export',json=payload).status_code==409


def test_active_queue_blocks_even_with_stale_reviewing_status(client,db):
    job=task(db);db.add(CleanTaskRun(clean_job_id=job.id,state='queued',mode='full'));db.commit()
    assert client.post('/api/export',json={'clean_job_id':job.id}).status_code==409


def test_category_permission_and_missing_job_precede_completion(client,db):
    job=task(db,category='camera');row(db,job,'pending')
    assert client.post('/api/export',json={'clean_job_id':job.id}).status_code==403
    assert client.post('/api/export',json={'clean_job_id':999999}).status_code==404


def test_async_worker_rechecks_and_does_not_write_file(client,db,monkeypatch):
    job=task(db);mr=row(db,job,'confirmed')
    result=client.post('/api/export',json={'clean_job_id':job.id}).json()
    mr.match_status='attrs_pending';db.commit()
    monkeypatch.setattr(api,'SessionLocal',lambda:db)
    monkeypatch.setattr(api,'export_match_job',lambda *args:pytest.fail('must not generate unfinished data'))
    api._run_export_thread(result['job_id'])
    export=db.get(ExportJob,result['job_id'])
    assert export.status=='error' and '全部清空' in export.error_msg and export.token is None


def test_download_rechecks_current_task_and_legacy_content(client,db,monkeypatch,tmp_path):
    monkeypatch.setattr(settings,'EXPORT_DIR',str(tmp_path))
    job=task(db);mr=row(db,job,'attrs_pending')
    export=ExportJob(clean_job_id=job.id,token='old',filename='old.xlsx',status='done',pending_rows=0)
    db.add(export);db.commit()
    wb=Workbook();wb.active.title='待补型号属性';wb.save(tmp_path/'old_old.xlsx')
    assert client.get('/api/export/download/old').status_code==409
    mr.match_status='confirmed';db.commit()
    assert client.get('/api/export/download/old').status_code==409
    wb.active.title='监控摄像头';wb.active.append(['产品系列','型号','调整后价格']);wb.save(tmp_path/'old_old.xlsx')
    assert client.get('/api/export/download/old').status_code==200
    export.pending_rows=1;db.commit()
    assert client.get('/api/export/download/old').status_code==409


@pytest.mark.parametrize('sheet',['待确认','争议复核','机型待核对','待补属性','监控摄像头-URL映射待确认'])
def test_legacy_pending_sheets_rejected(client,db,monkeypatch,tmp_path,sheet):
    monkeypatch.setattr(settings,'EXPORT_DIR',str(tmp_path))
    job=task(db);db.add(ExportJob(clean_job_id=job.id,token='legacy',filename='legacy.xlsx',status='done'));db.commit()
    wb=Workbook();wb.active.title=sheet;wb.save(tmp_path/'legacy_legacy.xlsx')
    assert client.get('/api/export/download/legacy').status_code==409


def test_legacy_truncated_url_sheet_and_corrupt_file_are_rejected(client,db,monkeypatch,tmp_path):
    monkeypatch.setattr(settings,'EXPORT_DIR',str(tmp_path))
    job=task(db);db.add(ExportJob(clean_job_id=job.id,token='truncated',filename='old.xlsx',status='done'));db.commit()
    wb=Workbook();wb.active.title='超长品类名称'*5;wb.active.title=wb.active.title[:31];wb.active.append(['型号']);wb.save(tmp_path/'truncated_old.xlsx')
    assert client.get('/api/export/download/truncated').status_code==409
    (tmp_path/'truncated_old.xlsx').write_bytes(b'broken file')
    assert client.get('/api/export/download/truncated').status_code==409


def test_filtered_worker_uses_exact_validated_tasks(db,monkeypatch):
    done=task(db);row(db,done,'confirmed')
    job=ExportJob(months=[202612],category_code='headphone',platforms=['jd'],period_type='month',status='pending');db.add(job);db.commit();export_id=job.id
    calls=[]
    monkeypatch.setattr(api,'SessionLocal',lambda:db)
    def scoped(*args,**kwargs):
        calls.append('scope')
        assert len(calls)==1,'do not re-evaluate export scope after locking'
        return [done.id]
    monkeypatch.setattr(api,'_filter_clean_job_ids',scoped)
    def generate(db,ids,prefix):
        assert ids==[done.id]
        return [{'filename':'complete.xlsx','token':'complete','rows':1,'pending_rows':0}]
    monkeypatch.setattr(api,'_export_match_jobs',generate)
    api._run_export_thread(export_id)
    assert db.get(ExportJob,export_id).status=='done'
