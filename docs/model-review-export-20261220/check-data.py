import json
import os
from pathlib import Path
import sqlite3
from collections import Counter
from openpyxl import load_workbook

out = Path(os.environ['QA_OUTPUT_DIR'])
runtime = Path(json.loads((out/'environment.json').read_text())['runtime'])
files = {'all':range(1,5103), 'filtered':range(1,5102), 'partial':range(5002,5021),
         'one':range(1,5002), 'processor':[5101]}
results = {}
with sqlite3.connect(runtime/'main.db') as db:
    batches = db.execute('SELECT operator,snapshot FROM model_review_batches').fetchall()
    assert len(batches) == len(files)
    for name, expected in files.items():
        book = load_workbook(out/(name+'.xlsx'),read_only=True)
        assert book.sheetnames == ['机型核对明细','机型汇总']
        rows = list(book.worksheets[0].values)[1:]
        assert [r[0] for r in rows] == list(expected)
        totals = Counter()
        for r in rows:
            i = r[0]
            mid = 1 if i<=5001 or i==5102 else i-5000
            title = ('范围外' if i==5102 else '命中') + f'-{i:04}'
            assert r[1:4] == (f'SKU{i}', title, f'https://example.invalid/{i}')
            assert r[9] == f'CAM-{mid:03}' and r[11] == 2
            totals[mid] += 1
        summary = list(book.worksheets[1].values)[1:]
        assert [(r[0],r[4],r[5],r[6]) for r in summary] == [
            (mid,n,n*2,None if mid==101 else '颜色') for mid,n in sorted(totals.items())]
        operator,snapshot = next((op,json.loads(s)) for op,s in batches if json.loads(s)['count']==len(expected))
        assert [i for part in snapshot['parts'] for i in part['ids']] == list(expected)
        assert operator == ('processor_test' if name=='processor' else 'admin_test')
        assert bool(snapshot.get('approved')) == (name=='filtered')
        results[name] = dict(rows=len(rows),groups=len(summary),qty=sum(r[5] for r in summary))
        book.close()
    actual = dict(db.execute('select id,match_status from match_results'))
    assert len(actual)==5106
    for i,status in actual.items():
        expected = 'confirmed' if i in (5002,5101,5103) else ('attrs_pending' if i<=5101 else 'model_pending')
        assert status==expected,(i,status)
    assert db.execute('select count(*) from raw_data').fetchone()[0]==5106
    assert db.execute('select is_disabled from match_results where id=5104').fetchone()[0]==1
    assert db.execute('select item_id, model_id from item_url_mappings order by item_id').fetchall()==[('SKU5002',2),('SKU5101',101)]
    results['states']=dict(Counter(actual.values()))
(out/'verification.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(results)
