"""Run deployed code with a READ ONLY database transaction; remove temporary exports on exit."""
from collections import Counter, defaultdict
from tempfile import TemporaryDirectory
import json
from sqlalchemy import text
from openpyxl import load_workbook
from app.models.database import SessionLocal
from app.models.schemas import MatchResult as R, RawDataRecord as Raw, ModelRecord as M, ModelSpec as S, MetadataSpec as D
from app.core.config import settings
from app.services.exporter import export_match_job

aliases={'使用场景':'使用场所','双目/多目':'单目&多目','是否带屏':'大屏'}
results=[]
for job in (455,454):
    with SessionLocal() as db, TemporaryDirectory(prefix='camera-export-check-') as tmp:
        db.execute(text('SET SESSION MAX_EXECUTION_TIME=20000'))
        db.execute(text('SET TRANSACTION READ ONLY'))
        settings.EXPORT_DIR=tmp
        data=db.query(R.model_id,Raw.item_id).join(Raw,Raw.id==R.raw_data_id).join(M,M.id==R.model_id).filter(
            R.clean_job_id==job,R.is_disabled==0,R.match_status.in_(['url_matched','matched','confirmed','ai_confirmed']),M.category_code=='camera').all()
        specs=defaultdict(dict)
        for mid,name,value in db.query(S.model_id,S.spec_name,S.spec_value).filter(S.model_id.in_({m for m,_ in data})):
            specs[mid][name]=value or ''
        fields=[d.spec_name for d in db.query(D).filter_by(category_code='camera').order_by(D.sort_order,D.spec_name,D.id)]
        assert len(fields)==8 and aliases.keys()<=set(fields)
        target=None
        expected=Counter()
        for mid,item in data:
            values=specs[mid]
            expected[(str(item),tuple(values.get(name,values.get(aliases.get(name),'')) for name in fields))]+=1
        file=export_match_job(db,job)[0]
        book=load_workbook(file['path'],read_only=True,data_only=True)
        try:
            rows=iter(book['监控摄像头-已处理'].values)
            headers=next(rows)
            assert list(headers[-8:])==fields
            seen=Counter()
            filled=Counter()
            for row in rows:
                v=dict(zip(headers,row))
                key=str(v['宝贝ID'])
                seen[(key,tuple(v[n] or '' for n in fields))]+=1
                for n in aliases:
                    if v[n]:filled[n]+=1
                if key=='10073307786457':
                    target={n:v[n] for n in fields}
            assert expected==seen, (job,sum((expected-seen).values()),sum((seen-expected).values()))
            if job==455:assert [target[n] for n in aliases]==['室内','单目','不支持']
            results.append(dict(job=job,rows=len(data),cells=len(data)*len(fields),matches=True,nonempty=filled,reported_item=target))
        finally:
            book.close()
            db.rollback()
print(json.dumps(results,ensure_ascii=False,indent=2))
