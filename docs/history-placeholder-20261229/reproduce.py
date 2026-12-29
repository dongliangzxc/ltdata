"""Recreate the 561/41 split with synthetic records only."""
import os, sys, tempfile, io, json
from pathlib import Path
root = Path(__file__).resolve().parents[2]
out = Path(os.environ.get('QA_OUTPUT_DIR', root/'outputs/history-placeholder-20261229'))
tmp = Path(tempfile.mkdtemp(prefix='history-qa-'))
os.environ.update(DATABASE_URL=f'sqlite:///{tmp}/main.db', ANALYTICS_DATABASE_URL=f'sqlite:///{tmp}/analytics.db',
                  UPLOAD_DIR=str(tmp/'uploads'), EXPORT_DIR=str(tmp/'exports'))
sys.path.insert(0,str(root/'backend'))
from app.models.database import Base, engine, SessionLocal
from app.models.schemas import ModelRecord, HistoricalMapping, Category
from app.api import historical_api as api
from openpyxl import Workbook
from fastapi import UploadFile
Base.metadata.create_all(engine)
book = Workbook()
sheet = book.active
sheet.append(['年','月','商场','品类码','标题','网址','品牌码','品牌','型号码','型号','销量'])
for i in range(602):
    conflict = i in [277,278] or 381 <= i < 420
    brand = "AUDIT" if conflict else "OTHERQA"
    sheet.append([2026,3,"虾皮","air",f"空气净化器 {i}",f"https://shopee.com.my/product/20001/{123450+i}",brand,brand,"无","无",2])
book.save(out/'空净.xlsx')
with SessionLocal() as db:
    db.add(Category(code="air",name="空净"))
    for brand,series in [('AUDIT','A'),('AUDIT','B'),('OTHERQA',None)]:
        db.add(ModelRecord(category_code="air",brand_code=brand,series=series,model_code="无",model_name="无"))
    db.commit()
    result = api.import_historical_mappings(UploadFile(io.BytesIO((out/'空净.xlsx').read_bytes()),filename='空净.xlsx'),db)
    result['linked'] = db.query(HistoricalMapping).filter(HistoricalMapping.model_id.isnot(None)).count()
    print(json.dumps(result,ensure_ascii=False,indent=2))
    expected = (561,41,561) if '--before' in sys.argv else (602,0,0)
    assert (result['success'],len(result['errors']),result['linked']) == expected
