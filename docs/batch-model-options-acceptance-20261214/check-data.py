"""Independent persisted SQL verification after both browser suites."""
import os,json,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/batch-model-options-20261214'))
e=json.loads((OUT/'environment.json').read_text());ids=e['ids'];before=json.loads((OUT/'data-before.json').read_text())
with sqlite3.connect(Path(e['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 for table in ['raw_data','model_specs','metadata_specs']:
  assert [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]==before[table],table
 created=db.execute("SELECT id FROM models WHERE model_code='QA-BATCH-NEW'").fetchone();assert created
 ids['models']['new']=created['id']
 for key,status,model in [('batchnew','model_pending','new'),('batch','model_pending','pending'),('batchfull','confirmed','normal')]:
  rows=db.execute('SELECT * FROM match_results WHERE clean_job_id=?',(ids[key+'_job'],)).fetchall()
  assert len(rows)=={'batch':6,'batchfull':3,'batchnew':2}[key]
  for r in rows:
   assert r['match_status']==status and r['model_id']==ids['models'][model],dict(r)
   raw=db.execute('SELECT * FROM raw_data WHERE id=?',(r['raw_data_id'],)).fetchone()
   mapping=db.execute('SELECT * FROM item_url_mappings WHERE item_id=?',(raw['item_id'],)).fetchone()
   if status=='confirmed':assert mapping and mapping['model_id']==ids['models'][model]
   else:assert mapping is None
 hidden=db.execute('SELECT * FROM match_results WHERE id=?',(ids['rows']['hidden0']['id'],)).fetchone()
 assert dict(hidden)==next(r for r in before['match_results'] if r['id']==hidden['id'])
 assert db.execute("SELECT count(*) FROM models WHERE brand_code='小天才'").fetchone()[0]==2056
result={'status':'passed','batchPending':6,'batchComplete':3,'batchNewPending':2,'checks':['SQL model/status match UI','complete confirmation mappings','pending models have no confirmed URL mappings','raw data and shared specifications unchanged','cross-category hidden record unchanged','2056 target-brand models retained']}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
