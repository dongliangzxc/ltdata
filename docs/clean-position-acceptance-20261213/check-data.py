"""Compare UI/API assertions with persisted SQL, publish contents and actual workbook."""
import json,sqlite3,os
from pathlib import Path
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-position-20261213'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];before=json.loads((OUT/'data-before.json').read_text());api=json.loads((OUT/'api-final.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 rows={r['id']:dict(r) for r in db.execute('SELECT * FROM match_results')};original={r['id']:r for r in before['match_results']}
 for key,fixture in ids['rows'].items():
  r=rows[fixture['id']];a=api[key];assert a['status']==200,(key,a)
  for field in ['model_id','match_status','clean_job_id','raw_data_id']:assert r[field]==a['body'][field],(key,field,r[field],a['body'].get(field))
 hidden=rows[ids['rows']['hidden0']['id']];assert hidden==original[hidden['id']]
 assert [dict(r) for r in db.execute('SELECT * FROM raw_data ORDER BY id')]==before['raw_data']
 for table in ['model_specs','metadata_specs']:
  assert [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]==before[table]
 assert [dict(r) for r in db.execute('SELECT * FROM models WHERE id <= ? ORDER BY id',(max(r['id'] for r in before['models']),))]==before['models']
 assert db.execute("SELECT count(*) FROM models WHERE model_code='QA-POSITION'").fetchone()[0]==1
 assert rows[ids['rows']['one0']['id']]['match_status']=='confirmed'
 assert rows[ids['rows']['tail19']['id']]['match_status']=='confirmed'
 assert rows[ids['rows']['retained20']['id']]['match_status']=='excluded'
 assert rows[ids['rows']['retained19']['id']]['match_status']=='excluded'
 assert rows[ids['rows']['retained18']['id']]['match_status']=='confirmed'
 for job,status in [('sameconfirm','confirmed'),('sameexclude','excluded')]:
  for n in [1,2,3]:assert rows[ids['rows'][job+str(n)]['id']]['match_status']==status
  assert rows[ids['rows'][job+'0']['id']]==original[ids['rows'][job+'0']['id']]
 transfers=[dict(r) for r in db.execute('SELECT * FROM match_transfer_logs')];assert len(transfers)==1,transfers
 transfer=transfers[0];assert transfer['from_clean_job_id']==ids['main_job'] and transfer['to_clean_job_id']==ids['target_job'];assert rows[transfer['match_result_id']]['clean_job_id']==ids['target_job']
 mappings={r['item_id']:dict(r) for r in db.execute('SELECT * FROM item_url_mappings')}
 raw={r['id']:r for r in before['raw_data']}
 mainrows=[r for r in rows.values() if r['clean_job_id']==ids['main_job']]
 for r in mainrows:
  if r['match_status']=='model_pending':assert raw[r['raw_data_id']]['item_id'] not in mappings
 models={r['id']:dict(r) for r in db.execute('SELECT * FROM models')}
 eligible={r['id'] for r in mainrows if r['match_status'] in ['matched','url_matched','confirmed','ai_confirmed'] and r['model_id'] in models and not r['is_disabled']}
with sqlite3.connect(Path(env['runtime'])/'analytics.db') as db:
 db.row_factory=sqlite3.Row;published=[dict(r) for r in db.execute('SELECT * FROM published_items')]
 assert {r['match_result_id'] for r in published}==eligible
 for r in published:
  source=rows[r['match_result_id']];assert r['model_code']==models[source['model_id']]['model_code'];assert r['brand_code']==models[source['model_id']]['brand_code'];assert r['clean_job_id']==ids['main_job']
wb=load_workbook(OUT/'match-results.xlsx',read_only=True,data_only=True)
flatten=lambda ws:{str(v) for row in ws.iter_rows(values_only=True) for v in row if v is not None}
allvalues=set().union(*(flatten(ws) for ws in wb.worksheets))
for r in mainrows:assert raw[r['raw_data_id']]['item_id'] in allvalues,(r['id'],r['match_status'])
for status,sheet in [('model_pending','机型待核对'),('disputed','争议复核'),('ignored','已忽略')]:
 assert sheet in wb.sheetnames,wb.sheetnames
 values=flatten(wb[sheet])
 for r in mainrows:
  if r['match_status']==status:assert raw[r['raw_data_id']]['item_id'] in values
processed=set().union(*(flatten(ws) for ws in wb.worksheets if ws.title.endswith('-已处理')))
for r in mainrows:
 item=raw[r['raw_data_id']]['item_id']
 if r['id'] in eligible:assert item in processed
 if r['match_status'] in ['model_pending','disputed','ignored','excluded','pending']:assert item not in processed
result={'status':'passed','apiSqlRowsCompared':len(rows),'publishedEligibleExactly':len(eligible),'workbookSheets':wb.sheetnames,'checks':['row status/model/task/raw ID API vs SQL','hidden task unchanged','all original raw records unchanged','shared models/spec definitions unchanged','only one test model created','pagination boundary records','same-title peers only','exactly one transfer with target ownership','incomplete models have no URL mapping','published set matches eligible status set','real Excel status split and item membership']}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False));wb.close()
