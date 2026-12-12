"""Exact candidate image, disposable internal MySQL only; never production RDS."""
from io import BytesIO
from decimal import Decimal
from types import SimpleNamespace
import subprocess,json,threading
from openpyxl import Workbook
from sqlalchemy import text,inspect
from sqlalchemy.exc import IntegrityError
from app.core.config import settings
from app.models.database import Base,engine,SessionLocal
from app.models.schemas import Country,ExchangeRate,MonthlyExchangeRate,RawDataRecord,UploadFileRecord
from app.services.monthly_exchange_rates import HEADERS,import_rates,RateImportConflict
from app.services.currency_service import build_rate_map,currency_amounts
from app.api.countries_api import upload_monthly_rates,delete_monthly_rate
from fastapi import HTTPException
from starlette.datastructures import UploadFile
assert '@exchange-rate-mysql/' in settings.DATABASE_URL
Base.metadata.create_all(engine);MonthlyExchangeRate.__table__.drop(engine)
with SessionLocal() as db:
 db.add_all([Country(code='CN',name_cn='中国',currency_code='CNY',region='domestic',is_active=1),Country(code='DE',name_cn='德国',currency_code='EUR',region='overseas',is_active=1),Country(code='US',name_cn='美国',currency_code='USD',region='overseas',is_active=1),Country(code='JP',name_cn='日本',currency_code='JPY',region='overseas',is_active=1),ExchangeRate(country_code='DE',currency_code='EUR',rate_to_cny=5),ExchangeRate(country_code='US',currency_code='USD',rate_to_cny=7.2)])
 up=UploadFileRecord(filename='isolated-mysql.xlsx');db.add(up);db.flush();raw=RawDataRecord(file_id=up.id,platform='amazon',country_code='DE',price=10,sales_amount=100);db.add(raw);db.commit();raw_id=raw.id
subprocess.run(['alembic','stamp','p88a1b2c3d4e5'],check=True)
subprocess.run(['alembic','upgrade','p89a1b2c3d4e5'],check=True)
assert inspect(engine).has_table('monthly_exchange_rates')
with engine.connect() as c:assert 'STRICT_TRANS_TABLES' in c.execute(text('SELECT @@sql_mode')).scalar()
def upload(db,rows):
 book=Workbook();book.active.append(HEADERS)
 for row in rows:book.active.append(row)
 stream=BytesIO();book.save(stream)
 return upload_monthly_rates(UploadFile(filename='rates.xlsx',file=BytesIO(stream.getvalue())),db,SimpleNamespace(is_admin=1,username='isolated_audit'))
with SessionLocal() as db:
 assert upload(db,[['亚马逊',202610,'DE',1.1,7],['amazon',202612,'德国',1.2,8],['虾皮',202611,'DE',1.3,9],['TK',202612,'US',1,7.2]])=={'inserted':4,'updated':0,'total':4}
 raw=db.get(RawDataRecord,raw_id);payload=currency_amounts(raw,build_rate_map(db));assert (payload['price_cny'],payload['price_usd'],payload['sales_amount_cny'],payload['sales_amount_usd'])==(80,12,800,120)
 assert upload(db,[['AMZ',202609,'DE',0.8,6]])['inserted']==1
 assert currency_amounts(raw,build_rate_map(db))['exchange_rate_month']==202612
 assert upload(db,[['亚马逊',202612,'DE',1.4,10]])['updated']==1
 assert currency_amounts(raw,build_rate_map(db))['price_usd']==14
 try:upload(db,[['亚马逊',202612,'DE',2,20],['TK',202613,'US',1,7.2]])
 except HTTPException as error:assert error.status_code==400
 else:raise AssertionError('invalid file accepted')
 assert currency_amounts(raw,build_rate_map(db))['price_cny']==100
 assert upload(db,[['TK',202612,'JP','0.00000001','0.12345678']])['inserted']==1
 precise=db.query(MonthlyExchangeRate).filter_by(platform='tiktok',country_code='JP').one();assert precise.rate_to_usd==Decimal('0.00000001') and precise.rate_to_cny==Decimal('0.12345678')
 db.rollback()
# Hold a real row lock in connection 1; connection 2 times out and rolls back its entire file.
result=[]
with SessionLocal() as locked:
 locked.query(MonthlyExchangeRate).filter_by(platform='amazon',country_code='DE',month=202612).with_for_update().one()
 def competing():
  with SessionLocal() as db:
   db.execute(text('SET SESSION innodb_lock_wait_timeout=1'))
   try:import_rates(db,[dict(platform='amazon',country_code='US',month=202612,currency_code='USD',rate_to_usd=1,rate_to_cny=7),dict(platform='amazon',country_code='DE',month=202612,currency_code='EUR',rate_to_usd=2,rate_to_cny=20)],'competing')
   except RateImportConflict:result.append('retryable_conflict')
   except Exception as error:result.append(type(error).__name__)
 worker=threading.Thread(target=competing);worker.start();worker.join(timeout=8);assert not worker.is_alive();assert result==['retryable_conflict'];locked.rollback()
with SessionLocal() as db:
 assert db.query(MonthlyExchangeRate).filter_by(platform='amazon',country_code='US').count()==0
 assert db.query(MonthlyExchangeRate).filter_by(platform='amazon',country_code='DE',month=202612).one().rate_to_cny==10
 current=db.query(MonthlyExchangeRate).filter_by(platform='amazon',country_code='DE',month=202612).one();delete_monthly_rate(current.id,db,SimpleNamespace(is_admin=1))
 assert currency_amounts(db.get(RawDataRecord,raw_id),build_rate_map(db))['exchange_rate_month']==202610
 for record in db.query(MonthlyExchangeRate).filter_by(platform='amazon',country_code='DE').all():db.delete(record)
 db.commit();payload=currency_amounts(db.get(RawDataRecord,raw_id),build_rate_map(db));assert payload['exchange_rate_source']=='legacy' and payload['price_cny']==50
 raw=db.get(RawDataRecord,raw_id);assert raw.price==10 and raw.sales_amount==100
 assert db.query(ExchangeRate).filter_by(country_code='DE').one().rate_to_cny==5
subprocess.run(['alembic','downgrade','p88a1b2c3d4e5'],check=True)
assert not inspect(engine).has_table('monthly_exchange_rates')
subprocess.run(['alembic','upgrade','p89a1b2c3d4e5'],check=True)
with engine.connect() as c:assert c.execute(text('SELECT price,sales_amount FROM raw_data WHERE id=:id'),{'id':raw_id}).one()==(Decimal('10.00'),Decimal('100.00'))
print(json.dumps({'strict_mysql':True,'upgrade_old_rows_preserved':True,'platform_latest':True,'direct_usd_cny':True,'old_month_and_update':True,'atomic_invalid':True,'eight_decimal_precision':True,'real_lock_timeout_full_rollback':True,'delete_fallback':True,'legacy_original_preserved':True,'downgrade_reupgrade':True}))
