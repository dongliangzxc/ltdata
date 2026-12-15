"""Read-only bounded production lookup for the reported product; no mutations."""
import json
from sqlalchemy import text
from app.models.database import SessionLocal
from app.models.schemas import RawDataRecord, MatchResult, ModelRecord, ModelSpec, MetadataSpec, ExportJob
out={}
with SessionLocal() as db:
 db.execute(text('SET SESSION MAX_EXECUTION_TIME=15000'))
 db.execute(text('SET TRANSACTION READ ONLY'))
 raws=db.query(RawDataRecord).filter(RawDataRecord.country_code=='CN', RawDataRecord.item_id=='618537335558').order_by(RawDataRecord.id.desc()).limit(20).all()
 out['raw']=[{k:getattr(r,k) for k in ['id','item_id','platform','month','item_name']} for r in raws]
 matches=db.query(MatchResult).filter(MatchResult.raw_data_id.in_([r.id for r in raws])).order_by(MatchResult.id.desc()).limit(50).all()
 out['matches']=[{k:getattr(m,k) for k in ['id','raw_data_id','clean_job_id','model_id','match_status','is_disabled']} for m in matches]
 models=db.query(ModelRecord).filter(ModelRecord.id.in_({m.model_id for m in matches if m.model_id})).all()
 out['models']=[{k:getattr(m,k) for k in ['id','model_code','model_name','brand_code','series','category_code','launch_year','launch_month','launch_price']} for m in models]
 out['specs']=[{k:getattr(s,k) for k in ['id','model_id','spec_name','spec_value']} for s in db.query(ModelSpec).filter(ModelSpec.model_id.in_([m.id for m in models])).all()]
 out['definitions']=[{k:getattr(s,k) for k in ['category_code','spec_name','required','sort_order']} for s in db.query(MetadataSpec).filter(MetadataSpec.category_code.in_({m.category_code for m in models})).all()]
 out['recent_exports']=[{k:getattr(e,k) for k in ['id','clean_job_id','category_code','status','filename','rows','created_at']} for e in db.query(ExportJob).filter(ExportJob.clean_job_id.in_({m.clean_job_id for m in matches})).order_by(ExportJob.id.desc()).limit(5).all()]
 db.rollback()
print(json.dumps(out,ensure_ascii=False,indent=2,default=str))
