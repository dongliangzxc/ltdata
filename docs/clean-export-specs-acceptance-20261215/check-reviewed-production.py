"""Read-only verification of the exact screenshot download entry; workbook stays in memory."""
import inspect,json,io,hashlib
from sqlalchemy import text
from openpyxl import load_workbook
from app.models.database import SessionLocal
from app.models.schemas import User,CleanJobRecord
from app.api.match_api import export_reviewed_matches
with SessionLocal() as db:
 db.execute(text('SET SESSION MAX_EXECUTION_TIME=15000'))
 job=db.get(CleanJobRecord,474)
 user=db.query(User).filter(User.is_active==1,User.is_admin==1).first()
 result=export_reviewed_matches(tab='all',clean_job_id=474,month=None,match_source=None,price_flag=None,keyword=None,id_keyword=None,platform=None,brand_keyword=None,model_keyword=None,category_code=None,series=None,coefficient_filter=None,db=db,current_user=user)
 w=load_workbook(io.BytesIO(result.body),read_only=True)
 out={'task':{'id':job.id,'task_name':job.task_name,'category_code':job.category_code,'platform':job.platform,'source_scope':job.source_scope},'headers':{},'rows':[],'function_source':inspect.getsource(export_reviewed_matches)}
 for s in w:
  rows=iter(s.values);headers=next(rows);out['headers'][s.title]=headers
  if '商品ID' in headers:
   i=headers.index('商品ID')
   out['rows'] += [dict(zip(headers,row)) for row in rows if str(row[i])=='618537335558']
 w.close();db.rollback()
 print(json.dumps(out,ensure_ascii=False,indent=2,default=str))
