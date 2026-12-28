"""Exercise migration and actual pivots on disposable MySQL only."""
from io import BytesIO
import subprocess
from sqlalchemy import inspect, text
from openpyxl import load_workbook
from app.models.database import Base, SessionLocal, engine
from app.models.analytics_db import AnalyticsBase, analytics_engine, AnalyticsSession, PublishedItem, PublishedItemSpec
from app.models import schemas as s

for conn in (engine, analytics_engine):
    assert conn.url.database == 'check_qa' and conn.url.host.startswith('monthly-report-db-')

def migrate(action, rev):
    subprocess.run(['alembic', action, rev], check=True)

Base.metadata.create_all(engine)
AnalyticsBase.metadata.create_all(analytics_engine)
with SessionLocal() as db:
    db.add(s.Category(name='智能门锁', code='smart_lock'))
    db.add(s.CleanJobRecord(id=1, category_code='smart_lock'))
    db.add(s.MetadataSpec(category_code='smart_lock', spec_name='室内屏幕', spec_type='text'))
    db.commit()

old = 'attribute_checks_20261228'
new = 'monthly_reports_20261228'
migrate('stamp', old)
migrate('upgrade', new)
assert inspect(engine).has_table('monthly_templates')
migrate('downgrade', old)
assert not inspect(engine).has_table('monthly_runs')
migrate('upgrade', 'head')
from app.services.monthly_reports import Design, generate, workbook
from app.api.monthly_reports import save, Save, options
from app.models.monthly_reports import MonthlyRun

with SessionLocal() as db, AnalyticsSession() as data:
    cat = db.query(s.Category).filter_by(code='smart_lock').one()
    user = s.User(username='tester', hashed_password='test-only', is_admin=1, is_active=1)
    db.add(user)
    db.commit()
    for i, (m, qty, week) in enumerate([(202601,30,0),(202601,10,0),(202512,20,0),(202501,5,0),(202601,700,1)], 1):
        data.add(PublishedItem(id=i, item_id=str(i), platform='jd', publish_job_id=i, clean_job_id=1,
            match_result_id=i, week_of_month=week, category_name=cat.name, brand_name='品牌甲',
            month=m, sales_qty=qty, sales_amount=qty*12))
    for i in (1,1,3,4):
        data.add(PublishedItemSpec(published_item_id=i, spec_name='室内屏幕',spec_value='带屏'))
    data.commit()
    d = Design(sheets=[dict(name='门锁',row='spec:室内屏幕',column='brand',
                            metrics=['qty','qty_share','qty_mom','qty_yoy','avg'])])
    template = save(cat.code, Save(name='月报',design=d), db, user)
    assert options(cat.code, db, data, user)['templates'] == [template]
    report = generate(db,data,cat,202601,d)
    rows = report['sheets'][0]['rows']
    assert rows[-1][1:6] == [40,1,1,7,12], rows
    assert next(r for r in rows if r[0]=='带屏')[1:3] == [30,.75]
    db.add(MonthlyRun(id='qa',owner_id=user.id,category_code=cat.code,status='done',result=report))
    db.commit()
    ws = load_workbook(BytesIO(workbook(db.get(MonthlyRun,'qa').result))).active
    assert ws['B6'].value == 40 and ws['C6'].number_format == '0.00%'
    assert db.execute(text('SELECT version_num FROM alembic_version')).scalar_one() == new
print('MYSQL_OK upgrade/downgrade/upgrade, existing category, template, spec deduplication, month vs week, growth, shares, Excel')
