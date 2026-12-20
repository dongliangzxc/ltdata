"""Production read-only check. Compare SQL to the deployed list code without exposing row contents."""
import inspect, json, re
from sqlalchemy import text
from app.models.database import SessionLocal
from app.api.match_api import list_pending, get_match_summary
from app.api.rules_api import list_filtered_items
from app.models.schemas import User

def read(fn, **kwargs):
    defaults = {name: p.default.default for name,p in inspect.signature(fn).parameters.items()
                if hasattr(p.default,'default') and name not in kwargs}
    return fn(**defaults, **kwargs)

with SessionLocal() as db:
    db.execute(text('SET TRANSACTION READ ONLY'))
    db.execute(text('SET SESSION MAX_EXECUTION_TIME=15000'))
    viewer = User(is_admin=0, category_permissions=['camera'], permissions=['processing_workbench'])
    job = 455
    status = db.execute(text('SELECT match_status FROM match_results WHERE clean_job_id=:job '
        'GROUP BY match_status ORDER BY count(*) DESC LIMIT 1'), {'job':job}).scalar_one()
    statuses = ['matched','url_matched'] if status=='matched' else [status,status]
    for low in [0, 10]:
        result = read(list_pending, clean_job_id=job, status=status, page_size=20, sales_min=low,
                      sort_by='sales_qty_desc', db=db, current_user=viewer)
        params = dict(job=job,low=low,s1=statuses[0],s2=statuses[1])
        where = (' FROM match_results m JOIN raw_data r ON m.raw_data_id=r.id '
                 'WHERE m.clean_job_id=:job AND m.match_status IN (:s1,:s2) AND r.sales_qty>=:low')
        expected = db.execute(text('SELECT count(*), coalesce(sum(r.sales_qty),0)'+where),params).one()
        top = db.execute(text('SELECT r.sales_qty'+where+' ORDER BY r.sales_qty DESC, m.id LIMIT 20'),params).scalars().all()
        assert (result.total,result.total_sales_qty)==tuple(expected)
        assert top==[row.sales_qty for row in result.items]
        if low == 0:
            assert len(top) == 20
        print('Review aggregate verified for sales_min',low,'page size',len(top))
    data = read(list_filtered_items,clean_job_id=job,page_size=20,db=db,current_user=viewer)
    expected = db.execute(text('SELECT count(*),coalesce(sum(r.sales_qty),0) FROM filtered_items f '
        'JOIN raw_data r ON f.raw_data_id=r.id WHERE f.clean_job_id=:job AND f.is_recovered=0'),{'job':job}).one()
    assert (data['total'], data['total_sales_qty']) == tuple(expected)
    print('Archive aggregate verified')
    for archive in (False, True):
        scope = (' FROM filtered_items f JOIN raw_data r ON f.raw_data_id=r.id '
                 'WHERE f.clean_job_id=:job AND f.is_recovered=0') if archive else where
        sample = db.execute(text('SELECT r.item_id,r.item_name'+scope+
            ' AND r.item_id IS NOT NULL AND r.item_name IS NOT NULL LIMIT 100'),params)
        for item_id, name in sample:
            a = re.search('[0-9a-zA-Z]{3,}',str(item_id))
            b = re.search('[0-9a-zA-Z一-龥]+',name)
            if a and b:
                break
        else:
            raise AssertionError('Missing product sample')
        fields = dict(item_id=a.group(),item_name=b.group()[:4])
        predicate = (' AND LOCATE(LOWER(:item_id),LOWER(r.item_id))>0'
                     ' AND LOCATE(LOWER(:item_name),LOWER(r.item_name))>0')
        aggregate = 'SELECT count(*),coalesce(sum(r.sales_qty),0)'
        expected = db.execute(text(aggregate+scope+predicate),dict(params,**fields)).one()
        assert expected[0]>0
        query = dict(clean_job_id=job,search_filters=json.dumps(fields),db=db,current_user=viewer)
        if archive:
            result = read(list_filtered_items,**query)
            assert (result['total'],result['total_sales_qty'])==tuple(expected)
        else:
            result = read(list_pending,status=status,sales_min=low,**query)
            assert (result.total,result.total_sales_qty)==tuple(expected)
            summary = read(get_match_summary,sales_min=low,**query)
            expected = db.execute(text(aggregate+' FROM match_results m JOIN raw_data r ON m.raw_data_id=r.id '
                'WHERE m.clean_job_id=:job AND r.sales_qty>=:low'+predicate),dict(params,**fields)).one()
            assert (summary.total,summary.total_sales_qty)==tuple(expected)
        print('Multi-field row count and sales verified:', 'archive' if archive else 'queue and summary')
    db.rollback()
