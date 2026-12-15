"""Independent read-only database/workbook comparison for the newly generated task export."""
import sys,json,hashlib
from collections import Counter
from pathlib import Path
from sqlalchemy import text
from openpyxl import load_workbook
from app.models.database import SessionLocal
from app.models.schemas import ExportJob,MatchResult,RawDataRecord,ModelRecord,ModelSpec,MetadataSpec
from app.core.config import settings
aliases={'续航方式':'续航方案','人员检测':'人员监测','人脸识别':'人脸识别开锁','指静脉':'指静脉开锁','掌静脉':'掌静脉开锁'}
with SessionLocal() as db:
 db.execute(text('SET SESSION MAX_EXECUTION_TIME=15000'));db.execute(text('SET TRANSACTION READ ONLY'))
 e=db.get(ExportJob,int(sys.argv[1]));assert e.clean_job_id==474 and e.status=='done'
 specs={}
 rows=db.query(MatchResult.model_id,RawDataRecord.item_id,RawDataRecord.month,RawDataRecord.platform).join(RawDataRecord,MatchResult.raw_data_id==RawDataRecord.id).join(ModelRecord,MatchResult.model_id==ModelRecord.id).filter(MatchResult.clean_job_id==474,MatchResult.match_status.in_(['matched','url_matched','confirmed','ai_confirmed']),MatchResult.is_disabled==0,ModelRecord.category_code=='smart_lock').all()
 for s in db.query(ModelSpec).filter(ModelSpec.model_id.in_({r[0] for r in rows})):specs.setdefault(s.model_id,{})[s.spec_name]=s.spec_value
 model_keys={}
 for mid,item,month,platform in rows:
  key=(str(item),month,platform);assert key not in model_keys,'nonunique product key';model_keys[key]=mid
 names=[s.spec_name for s in db.query(MetadataSpec).filter_by(category_code='smart_lock')]
 path=Path(settings.EXPORT_DIR)/f'{e.token}_{e.filename}';w=load_workbook(path,read_only=True);sheet=w['智能门锁-已处理'];it=iter(sheet.values);headers=next(it);seen=set();counts=Counter();errors=[];cells=0
 for values in it:
  row=dict(zip(headers,values));key=(str(row['宝贝ID']),row['月'],row['平台']);assert key in model_keys,key;seen.add(key);values=specs.get(model_keys[key],{})
  for name in names:
   expected=values[name] if name in values else values.get(aliases.get(name),'')
   if row.get(name) not in (None,''):counts[name]+=1
   if (row.get(name) or '')!=(expected or ''):errors.append({'key':key,'field':name,'expected':expected,'actual':row.get(name)})
   cells+=1
 w.close();assert seen==set(model_keys);assert not errors,errors[:10]
 # Ensure generation has not modified the target model/attribute data.
 payload=[list(r) for r in db.execute(text('SELECT id,model_id,spec_name,spec_value FROM model_specs WHERE model_id=95803 ORDER BY id'))]
 result={'export_id':e.id,'task':474,'rows_checked':len(seen),'models_checked':len(specs),'fields':len(names),'cells_checked':cells,'all_cells_match_database':True,'nonempty_alias_columns':{k:counts[k] for k in aliases},'reported_model_specs_sha256':hashlib.sha256(json.dumps(payload,ensure_ascii=False,default=str).encode()).hexdigest()}
 db.rollback();print(json.dumps(result,ensure_ascii=False,indent=2))
