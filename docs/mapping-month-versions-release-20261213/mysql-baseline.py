"""Old actual API schema on a disposable strict MySQL database only."""
import json
from pathlib import Path
from sqlalchemy import text
from app.models.database import Base,engine,SessionLocal
from app.models.analytics_db import AnalyticsBase,analytics_engine
from app.models.schemas import Category,Country,ModelRecord,ItemUrlMapping,UploadFileRecord,RawDataRecord,CleanedDataRecord,CleanJobRecord
assert engine.url.database.startswith('mapping_'),'Disposable DB required'
Base.metadata.create_all(engine);AnalyticsBase.metadata.create_all(analytics_engine)
with engine.begin() as c:c.execute(text('CREATE TABLE alembic_version(version_num VARCHAR(32) PRIMARY KEY)'));c.execute(text("INSERT INTO alembic_version VALUES('p91a1b2c3d4e5')"))
with SessionLocal() as db:
 db.add_all([Category(code='headphone',name='耳机'),Category(code='camera',name='相机'),Country(code='CN',name_cn='中国',currency_code='CNY',is_active=1)])
 aug=ModelRecord(category_code='headphone',brand_code='QA',model_code='QA-AUG9000',status='active');may=ModelRecord(category_code='headphone',brand_code='QA',model_code='QA-MAY9000',status='active');db.add_all([aug,may]);db.flush()
 for item,year,month,model,enabled in [('111',2026,8,aug.id,1),('222',None,None,may.id,1),('333',2026,10,may.id,0),('444',2026,12,aug.id,1)]:db.add(ItemUrlMapping(platform='jd',item_id=item,item_url='https://item.jd.com/'+item+'.html',category_code='headphone',brand_code='QA',model_id=model,data_year=year,data_month=month,is_enabled=enabled,enablement_auto=enabled))
 jobs={}
 for name,month,item in [('september',202609,'111'),('june',202606,'111'),('fallback',202611,'222')]:
  f=UploadFileRecord(filename=name+'.xlsx',platform='jd',status='done',row_count=1);db.add(f);db.flush()
  j=CleanJobRecord(file_ids=[f.id],rules={'dedup':True},category_code='headphone',dispatch_category_code='headphone',platform='jd',status='reviewing',row_in=1,row_out=1,source_scope={'months':[month]});db.add(j);db.flush();jobs[name]=j.id
  raw=RawDataRecord(file_id=f.id,platform='jd',country_code='CN',item_id=item,item_url='https://item.jd.com/'+item+'.html',item_name='无可识别的测试商品',brand_raw='unknown',month=month,week_of_month=0,price=100,sales_qty=1,sales_amount=100);db.add(raw);db.flush();db.add(CleanedDataRecord(raw_data_id=raw.id,clean_job_id=j.id,platform='jd',item_id=item,item_url=raw.item_url,item_name=raw.item_name,brand_raw=raw.brand_raw,month=month,week_of_month=0,price=100,sales_qty=1,sales_amount=100))
 db.commit()
 with engine.connect() as c:old=[dict(r._mapping) for r in c.execute(text('SELECT * FROM item_url_mappings ORDER BY id'))]
 print(json.dumps({'august':aug.id,'may':may.id,'jobs':jobs,'old':old},default=str))
