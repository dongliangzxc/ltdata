"""Inspect an existing export only; never create or alter production files."""
import json,hashlib
from pathlib import Path
from openpyxl import load_workbook
from app.models.database import SessionLocal
from app.models.schemas import ExportJob
from app.core.config import settings
out={}
with SessionLocal() as db:
 e=db.get(ExportJob,294)
 p=Path(settings.EXPORT_DIR)/f'{e.token}_{e.filename}'
 out['export_id']=e.id;out['exists']=p.exists()
 if p.exists():
  w=load_workbook(p,read_only=True,data_only=True)
  for s in w:
   rows=iter(s.values);headers=next(rows)
   if '宝贝ID' not in headers:continue
   i=headers.index('宝贝ID')
   for row in rows:
    if str(row[i])=='618537335558':out['sheet']=s.title;out['row']=dict(zip(headers,row))
  w.close()
out['exporter_sha256']=hashlib.sha256(Path('/app/app/services/exporter.py').read_bytes()).hexdigest()
print(json.dumps(out,ensure_ascii=False,indent=2,default=str))
