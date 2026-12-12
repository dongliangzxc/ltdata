"""Run only inside a disposable, internally networked MySQL test container."""
import io
import json
import subprocess
from types import SimpleNamespace

import pandas as pd
from pydantic import ValidationError
from sqlalchemy import text, inspect
from starlette.datastructures import UploadFile
from app.core.config import settings
from app.models.database import Base, engine, SessionLocal
from app.models.schemas import Category, MetadataSpec, MetadataSpecIn
from app.api.metadata import create_metadata, update_metadata, list_metadata, import_metadata

assert '@spec-order-mysql/' in settings.DATABASE_URL
Base.metadata.create_all(engine)
with engine.begin() as c:
    c.execute(text('ALTER TABLE metadata_specs DROP COLUMN sort_order'))
    c.execute(text("INSERT INTO metadata_specs (category_code,spec_name,spec_type,required,single_select,created_at,updated_at) VALUES ('TV','Legacy','文本型',0,1,NOW(),NOW())"))
    original=c.execute(text('SELECT id,category_code,spec_name,spec_type,required,single_select,created_at,updated_at FROM metadata_specs')).all()
subprocess.run(['alembic','stamp','p87a1b2c3d4e5'],check=True)
subprocess.run(['alembic','upgrade','p88a1b2c3d4e5'],check=True)
with engine.connect() as c:
    assert c.execute(text('SELECT id,category_code,spec_name,spec_type,required,single_select,created_at,updated_at FROM metadata_specs')).all()==original
    assert c.execute(text('SELECT sort_order FROM metadata_specs')).scalar()==0
    assert 'STRICT_TRANS_TABLES' in c.execute(text('SELECT @@sql_mode')).scalar()
admin=SimpleNamespace(is_admin=1,category_permissions=[])
with SessionLocal() as db:
    db.add_all([Category(code='TV',name='TV'),Category(code='AC',name='AC')]);db.commit()
    p=lambda name,category='TV',**kw:MetadataSpecIn(category_code=category,spec_name=name,spec_type='文本型',**kw)
    first=create_metadata(p('Z',sort_order=2147483647),db,admin)
    other=create_metadata(p('Z','AC',sort_order=2),db,admin)
    update_metadata(first.id,p('Z',sort_order=10),db,admin)
    assert update_metadata(first.id,p('Z'),db,admin).sort_order==10
    buffer=io.BytesIO();pd.DataFrame([{'品类码':'TV','规格名称':'Z','规格类型':'文本型','规格值':'NEW'},{'品类码':'TV','规格名称':'Imported','规格类型':'文本型'}]).to_excel(buffer,sheet_name='元数据',index=False)
    import_metadata(UploadFile(filename='specs.xlsx',file=io.BytesIO(buffer.getvalue())),db,admin)
    rows=list_metadata('TV',None,1,200,db,admin).items
    assert [(r.spec_name,r.sort_order) for r in rows]==[('Imported',0),('Legacy',0),('Z',10)]
    assert db.get(MetadataSpec,other.id).sort_order==2
    assert db.get(MetadataSpec,first.id).spec_values=='NEW'
    for value in [-1,2147483648,1.1,None,True]:
        try:p('bad',sort_order=value)
        except ValidationError:pass
        else:raise AssertionError(value)
subprocess.run(['alembic','downgrade','p87a1b2c3d4e5'],check=True)
assert 'sort_order' not in [c['name'] for c in inspect(engine).get_columns('metadata_specs')]
subprocess.run(['alembic','upgrade','p88a1b2c3d4e5'],check=True)
print(json.dumps({'mysql_strict':True,'upgrade_old_rows_preserved':True,'old_default':0,'max_integer':True,'category_isolation':True,'legacy_update':True,'mysql_excel_upsert_preserves_order':True,'invalid_values':5,'downgrade_and_reupgrade':True}))
