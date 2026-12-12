"""Seed only the disposable MySQL instance using the old formal schema."""
import json
from sqlalchemy import text
from app.models.database import Base,engine,SessionLocal
from app.models.schemas import Category,Country,BrandRecord,ModelRecord,ItemUrlMapping,UploadFileRecord,RawDataRecord,CleanedDataRecord,CleanJobRecord
from app.models.analytics_db import AnalyticsBase,analytics_engine
Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with engine.begin() as c:
 c.execute(text('CREATE TABLE alembic_version (version_num VARCHAR(32) PRIMARY KEY)'))
 c.execute(text("INSERT INTO alembic_version VALUES ('p89a1b2c3d4e5')"))
with SessionLocal() as db:
 db.add_all([Category(code='headphone',name='耳机'),Category(code='camera',name='摄像头'),Country(code='CN',name_cn='中国',currency_code='CNY',is_active=1),BrandRecord(brand_code='AUDIT',brand_name='验收品牌',status='active')])
 model=ModelRecord(category_code='headphone',brand_code='AUDIT',brand_name='验收品牌',model_code='AUDIT-X9000',status='active');db.add(model);db.flush()
 for item,month,enabled in [('111',10,1),('112',9,1),('113',11,1),('114',None,1),('115',10,0)]:
  db.add(ItemUrlMapping(platform='jd',item_id=item,item_url='https://item.jd.com/'+item+'.html',model_id=model.id,brand_code='AUDIT',category_code='headphone',data_year=2026 if month else None,data_month=month,is_enabled=enabled))
 jobs={}
 for name,months,week in [('november',[202611],0),('december',[202612],0),('weekly',[202611],2),('mixed',[202611,202612],0)]:
  f=UploadFileRecord(filename=name+'.xlsx',platform='jd',status='done',row_count=len(months));db.add(f);db.flush()
  j=CleanJobRecord(file_ids=[f.id],rules={'dedup':True},category_code='headphone',dispatch_category_code='headphone',platform='jd',status='done',row_in=len(months),row_out=len(months),source_scope={'months':months});db.add(j);db.flush();jobs[name]=j.id
  for month in months:
   raw=RawDataRecord(file_id=f.id,platform='jd',country_code='CN',item_id='raw-'+name+'-'+str(month),item_url='https://item.jd.com/111.html',item_name='无法识别的验收商品 '+name,brand_raw='unknown',month=month,week_of_month=week,price=100,sales_qty=1,sales_amount=100);db.add(raw);db.flush()
   db.add(CleanedDataRecord(raw_data_id=raw.id,clean_job_id=j.id,platform='jd',item_id=raw.item_id,item_url=raw.item_url,item_name=raw.item_name,brand_raw=raw.brand_raw,month=month,week_of_month=week,price=100,sales_qty=1,sales_amount=100))
 db.commit()
 with engine.connect() as c:rows=[dict(r._mapping) for r in c.execute(text('SELECT * FROM item_url_mappings ORDER BY id'))]
 print(json.dumps({'model':model.id,'jobs':jobs,'old_mappings':rows},default=str))
