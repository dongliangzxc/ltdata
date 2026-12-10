# coding: utf-8
"""Independently check SQLite state and real downloaded workbook/manual evidence."""
from pathlib import Path
import json,sqlite3
import openpyxl
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/overseas-dispatch-20261210'
env=json.loads((OUT/'environment.json').read_text());report=json.loads((OUT/'browser-results.json').read_text());related=json.loads((OUT/'browser-related-results.json').read_text())
for r,n in [(report,8),(related,2)]:
    assert len(r['checks'])==n and all(x['status']=='passed' for x in r['checks']),r
    assert not r['pageErrors'] and not r['serverErrors'] and not r.get('failure')
ids=[f['id'] for f in report['files']];placeholders=','.join('?' for _ in ids);final=report['finalBatch']
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
    raw=db.execute(f'SELECT id,file_id,platform,source_category_name FROM raw_data WHERE file_id IN ({placeholders})',ids).fetchall()
    assert len(raw)==3 and {r[1] for r in raw}==set(ids) and all(r[3] is None for r in raw)
    assert db.execute('SELECT COUNT(*) FROM dispatch_items WHERE batch_id=?',(report['checks'][0]['evidence']['id'],)).fetchone()[0]==0
    items=db.execute('SELECT raw_data_id,category_code FROM dispatch_items WHERE batch_id=?',(final['id'],)).fetchall()
    for code in ['airpurifier','speaker']:assert {r[0] for r in items if r[1]==code}=={r[0] for r in raw}
    assert len(items)==6 and len(set(items))==6
    batches=db.execute('SELECT status,total_rows,dispatched_rows,unmatched_rows,batch_key FROM dispatch_batches WHERE id=?',(final['id'],)).fetchone()
    assert batches==('done',3,6,0,report['files'][0]['batch_key'])
    jobs=db.execute('SELECT status,success_batches,failed_batches,skipped_batches FROM dispatch_redispatch_jobs ORDER BY id').fetchall()
    assert jobs==[('done',1,0,0),('done',0,0,1)]
    domestic=db.execute("SELECT month,week_of_month,COUNT(*) FROM raw_data WHERE item_id='same-domestic-sku' GROUP BY month,week_of_month ORDER BY week_of_month").fetchall()
    assert domestic==[(202609,0,1),(202609,5,1)]
book=openpyxl.load_workbook(OUT/'airpurifier.xlsx',read_only=True);download_ids=[]
for sheet in book:
    rows=list(sheet.values);header=rows[0];idx=header.index('_raw_data_id');download_ids += [r[idx] for r in rows[1:]]
book.close();assert len(download_ids)==3 and set(download_ids)=={r[0] for r in raw}
assert (OUT/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
result={'browserGroups':10,'legacyRawSourcesUnchanged':3,'allUploadFilesIncluded':3,'finalDispatchItems':6,'noDuplicateItems':True,'originalZeroBatchPreserved':True,'redispatchSuccessAndSkip':True,'domesticSameSKUMonthWeekIsolated':True,'downloadContainsExactlyThreeOverseasRows':True,'manualExact':True}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
