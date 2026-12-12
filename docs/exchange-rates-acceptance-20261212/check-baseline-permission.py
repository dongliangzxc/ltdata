"""Reproduce the pre-change detail permission defect through its actual ASGI route."""
import os,sys,tempfile,json
from pathlib import Path
from types import SimpleNamespace
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/exchange-rates-20261212'
BASE=OUT/'baseline/backend';runtime=Path(tempfile.mkdtemp(prefix='luotu-fx-baseline-permission-'))
os.environ.update(DATABASE_URL=f'sqlite:///{runtime}/main.db',ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',UPLOAD_DIR=str(runtime/'uploads'),EXPORT_DIR=str(runtime/'exports'),LLM_ENABLED='false',CLEAN_BACKGROUND_ENABLED='false',TRANSLATION_ENABLED='false')
sys.path.insert(0,str(BASE))
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.models.database import Base,get_db
from app.models.schemas import Country,ExchangeRate,Category,UploadFileRecord,RawDataRecord,CleanJobRecord,MatchResult
from app.core.auth_deps import get_current_user
from app.api.match_api import router
engine=create_engine('sqlite:///:memory:',connect_args={'check_same_thread':False},poolclass=StaticPool)
Base.metadata.create_all(engine);Session=sessionmaker(bind=engine)
with Session() as db:
    db.add_all([Category(code='camera',name='相机'),Category(code='tablet',name='平板'),Country(code='DE',name_cn='德国',currency_code='EUR',is_active=1),ExchangeRate(country_code='DE',currency_code='EUR',rate_to_cny=5)])
    upload=UploadFileRecord(filename='permission-baseline.xlsx');db.add(upload);db.flush()
    job=CleanJobRecord(file_ids=[upload.id],category_code='tablet',dispatch_category_code='tablet',status='reviewing');db.add(job);db.flush()
    raw=RawDataRecord(file_id=upload.id,country_code='DE',platform='amazon',item_name='隔离平板数据',price=10,sales_amount=100);db.add(raw);db.flush()
    mr=MatchResult(clean_job_id=job.id,raw_data_id=raw.id,match_status='pending');db.add(mr);db.commit();match_id=mr.id
app=FastAPI();app.include_router(router)
def db_override():
    with Session() as db:yield db
app.dependency_overrides[get_db]=db_override
app.dependency_overrides[get_current_user]=lambda:SimpleNamespace(is_admin=0,category_permissions=['camera'],permissions=['processing_workbench'],username='baseline_limited')
response=TestClient(app).get(f'/api/match/items/{match_id}/review-detail')
assert response.status_code==200,response.text
body=response.json();assert body['price']==10 and body['price_cny']==50
report={'source':str(BASE),'environment':'disposable SQLite; actual baseline ASGI route; current-user dependency represents a camera-only account','account_category_permissions':['camera'],'requested_job_category':'tablet','expected_status':404,'actual_status':response.status_code,'exposed_test_fields':{'price':body['price'],'price_cny':body['price_cny']},'conclusion':'Pre-change route returns another category. Current route is covered by passing category tests and browser B09.'}
(OUT/'permission-before-fix.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(report)
