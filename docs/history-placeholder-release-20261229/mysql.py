"""Exercise import, references, re-upload and real ambiguity on disposable MySQL only."""
from app.models.database import Base, SessionLocal, engine
from app.models import schemas as m
from app.api.historical_api import _import_historical_standard_stream, _preview_stats_for_rows
from app.services.matcher import history_brand_references, _is_pending_placeholder_model

assert engine.url.database == 'check_qa' and engine.url.host.startswith('history-placeholder-db-')
Base.metadata.create_all(engine)
with SessionLocal() as db:
    db.add(m.Category(code="air",name="空净"))
    db.flush()
    for code, series in [('无','A'),('无','B'),('REAL','A'),('REAL','B'),('AIR900',None)]:
        model=m.ModelRecord(brand_code='AUDIT',category_code='air',series=series,model_code=code,model_name=code)
        db.add(model)
        assert _is_pending_placeholder_model(model) == (code=='无')
    db.commit()
    rows=[{'年':2026,'月':3,'商场':'虾皮','标题':f'空净 {i}','品牌码':'AUDIT','品类码':'air',
           '型号':code,'型号码':code,'网址':f'https://shopee.com.my/product/20001/{123450+i}'}
          for i,code in enumerate(['无','待补','无','待补型号'])]
    assert _preview_stats_for_rows(db,rows)['auto_create_model_count']==0
    result=_import_historical_standard_stream(db,lambda:iter(rows),'air')
    assert result['created']==4 and not result['errors'],result
    h=m.HistoricalMapping
    assert db.query(h).filter(h.model_id.isnot(None)).count()==0
    cd=m.CleanedDataRecord(raw_data_id=1,item_url=rows[0]['网址'],platform='shopee',month=202604)
    assert history_brand_references(db,'air',[cd])=={1:'AUDIT'}
    assert history_brand_references(db,'other',[cd])=={}
    cd.month=202605
    assert history_brand_references(db,'air',[cd])=={}
    rows[0]['型号码']='AIR900'
    rows[1]['型号码']='REAL'
    result=_import_historical_standard_stream(db,lambda:iter(rows[:2]),'supplement')
    assert result['updated']==1 and result['errors']==[{'row':3,'reason':'型号码「REAL」匹配到多个型号'}],result
    assert db.query(h).count()==4 and db.query(m.ModelRecord).count()==5
    assert db.query(h).filter(h.model_id.isnot(None)).one().model_code=='AIR900'
    print('MYSQL_HISTORY_OK: placeholders, previous month, category scope, conflict, real model update')
