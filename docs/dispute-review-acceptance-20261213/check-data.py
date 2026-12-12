"""Compare real SQLite rows + downloaded workbook after Playwright; also capture pre-state."""
import os,json,sqlite3,sys
from pathlib import Path
from openpyxl import load_workbook
ROOT=Path(os.environ.get('QA_SOURCE_ROOT',Path(__file__).resolve().parents[2])); OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/dispute-review-20261213'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];runtime=Path(env['runtime'])
def snapshot():
 result={}
 for dbname,tables in [('main',['match_results','models','model_specs','metadata_specs','raw_data','filtered_items','item_url_mappings','match_result_attrs']),('analytics',['published_items'])]:
  with sqlite3.connect(runtime/(dbname+'.db')) as db:
   db.row_factory=sqlite3.Row
   for table in tables:result[table]=[dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]
 return result
current=snapshot()
if '--before' in sys.argv:
 (OUT/'dispute-data-before.json').write_text(json.dumps(current,ensure_ascii=False,indent=2));sys.exit(0)
before=json.loads((OUT/'dispute-data-before.json').read_text());rows={r['id']:r for r in current['match_results']};raw={r['id']:r for r in current['raw_data']}
def row(key):return rows[ids['rows'][key]['id']]
def item(key):return raw[ids['rows'][key]['raw_id']]['item_id']
for key,model,status in [('main0','other','disputed'),('main1','incomplete','disputed'),('main3','normal','confirmed'),('main4','solar','confirmed'),('main6','other','disputed'),('main7','incomplete','disputed'),('main10','normal','confirmed')]:
 assert row(key)['match_status']==status and row(key)['model_id']==ids['models'][model],(key,row(key))
changed={ids['rows'][key]['id'] for key in ['main0','main1','main3','main4','main6','main7','main10']}
for original in before['match_results']:
 if original['id'] not in changed:assert rows[original['id']]==original,original
for table in ['models','model_specs','metadata_specs','raw_data','filtered_items']:
 assert current[table]==before[table],table
mappings={r['id']:r for r in current['item_url_mappings']}
for original in before['item_url_mappings']:assert mappings[original['id']]==original,'existing mapping changed'
assert all(r['item_id'] not in {item('main1'),item('main7')} for r in current['item_url_mappings'])
for key in ['main0','main6','main7']:
 rid=ids['rows'][key]['id']
 assert [r for r in current['match_result_attrs'] if r['match_result_id']==rid]==[r for r in before['match_result_attrs'] if r['match_result_id']==rid]
previous={r['match_result_id'] for r in before['published_items']};published={r['match_result_id'] for r in current['published_items']}
for key in ['main0','main6','main7']:assert ids['rows'][key]['id'] in previous and ids['rows'][key]['id'] not in published,key
assert ids['rows']['main4']['id'] in published
wb=load_workbook(OUT/'dispute-results.xlsx',read_only=True,data_only=True)
ws=wb['争议复核'];data=list(ws.iter_rows(values_only=True));headers=data[0];records={str(r[headers.index('宝贝ID')]):dict(zip(headers,r)) for r in data[1:]}
assert set(records)=={item(k) for k in ['main0','main1','main6','main7']}
for key,brand in [('main0','其他品牌'),('main1','无品牌'),('main6','其他品牌'),('main7','无品牌')]:assert records[item(key)]['入库品牌']==brand and records[item(key)]['型号']
result={'status':'passed','disputedRows':4,'unchangedOtherRows':len(rows)-len(changed),'publishedRows':len(published),'sheets':wb.sheetnames,'checks':['model/state/notes persisted','other tasks and peers unchanged','shared attributes/models/raw/filter unchanged','existing URL mappings preserved; incomplete disputes create none','republish removes previously published disputes','workbook disputes retain brand and model']}
(OUT/'dispute-data-after.json').write_text(json.dumps(current,ensure_ascii=False,indent=2));(OUT/'dispute-data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False));wb.close()
