"""Add three 26-row queues to the existing isolated FastAPI fixture before snapshot."""
from pathlib import Path

fixture = Path(__file__).resolve().parents[1]/'sales-amount-sort-acceptance-20261214/server.py'
code = fixture.read_text()
marker = "            ids['batch']=[]"
assert code.count(marker) == 1
seed = """
            for group in ('matched','confirmed','excluded'):
                ids[group] = []
                for i,amount in enumerate(amounts):
                    title = f'{group}-{i:02d}'
                    r = raw(title,i,amount)
                    db.add(CleanedDataRecord(clean_job_id=job.id,raw_data_id=r.id,item_name=title,
                        sales_qty=r.sales_qty,sales_amount=amount,price=r.price,brand_std='QA'))
                    status = 'url_matched' if group=='matched' and i%2 else group
                    mr = MatchResult(clean_job_id=job.id,raw_data_id=r.id,match_status=status,
                        matched_by='auto' if group=='matched' else 'manual',
                        model_id=None if group=='excluded' else model.id,brand_identified=1)
                    db.add(mr)
                    db.flush()
                    ids[group].append(mr.id)
"""
exec(compile(code.replace(marker,seed+marker),str(fixture),'exec'))
