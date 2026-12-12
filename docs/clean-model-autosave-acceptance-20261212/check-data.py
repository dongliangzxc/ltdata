"""Independent persisted SQL checks after real browser actions."""
import json,sqlite3,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-model-autosave-20261212'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];before=json.loads((OUT/'data-before.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 rows={r['id']:dict(r) for r in db.execute('SELECT * FROM match_results')}
 original={r['id']:r for r in before['match_results']}
 def record(key):return rows[ids['rows'][key]['id']]
 def assert_record(key,model,status):
  r=record(key);assert r['model_id']==ids['models'][model] and r['match_status']==status,(key,r)
 assert_record('main0','other','confirmed');assert_record('main1','incomplete','model_pending');assert_record('main2','normal','model_pending');assert_record('main3','normal','confirmed');assert_record('main6','other','confirmed');assert_record('main10','normal','confirmed');assert_record('main11','normal','confirmed');assert_record('main12','normal','confirmed')
 hidden=record('hidden0');assert hidden==original[hidden['id']],'hidden task changed'
 for key in ['main4','main7','main8','main9']:
  r=record(key);assert r==original[r['id']],f'{key} unexpectedly changed'
 mappings={r['item_id']:dict(r) for r in db.execute('SELECT * FROM item_url_mappings')}
 raw={r['id']:r for r in before['raw_data']}
 def item(key):return raw[ids['rows'][key]['raw_id']]['item_id']
 for key,model in [('main0','other'),('main3','normal'),('main6','other'),('main10','normal')]:assert mappings[item(key)]['model_id']==ids['models'][model]
 assert item('main1') not in mappings,'incomplete selection must not publish URL mapping'
 assert mappings[item('main2')]['model_id']==ids['models']['a'],'revert and staged assignment must retain existing URL mapping'
 for table in ['model_specs','metadata_specs']:
  assert [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]==before[table],f'{table} changed'
 # Only the new model's empty identity is created; existing model data stays intact.
 assert [dict(r) for r in db.execute('SELECT * FROM models WHERE id <= ? ORDER BY id',(max(r['id'] for r in before['models']),))]==before['models']
 result={'persisted_rows':len(rows),'checks':['single full/incomplete save','batch confirmation','revert snapshot','limited user save','hidden task unchanged','untouched existing states','full-only URL mapping updates','revert mapping retention','shared specs and metadata unchanged','existing models unchanged'],'status':'passed'}
with sqlite3.connect(Path(env['runtime'])/'analytics.db') as db:
 db.row_factory=sqlite3.Row
 published=[dict(r) for r in db.execute('SELECT * FROM published_items')]
 published_ids={r['match_result_id'] for r in published}
 for key in ['main0','main3','main6','main10','main11','main12','main13']:assert ids['rows'][key]['id'] in published_ids,key
 for key in ['main1','main2','main5','main9','hidden0']:assert ids['rows'][key]['id'] not in published_ids,key
 assert next(r for r in published if r['match_result_id']==ids['rows']['main0']['id'])['model_code']=='K2'
 assert all(r['clean_job_id']==ids['main_job'] for r in published)
from openpyxl import load_workbook
wb=load_workbook(OUT/'match-results.xlsx',read_only=True,data_only=True)
assert '机型待核对' in wb.sheetnames and '待补型号属性' in wb.sheetnames,wb.sheetnames
flatten=lambda ws:{str(v) for row in ws.iter_rows(values_only=True) for v in row if v is not None}
staged=flatten(wb['机型待核对'])
for key in ['main1','main2','main5']:assert item(key) in staged,key
processed=set().union(*(flatten(ws) for ws in wb.worksheets if ws.title.endswith('-已处理')))
assert item('main0') in processed
ws=next(ws for ws in wb.worksheets if ws.title.endswith('-已处理'))
export_rows=list(ws.iter_rows(values_only=True));headers=export_rows[0]
record=next(dict(zip(headers,row)) for row in export_rows[1:] if str(row[headers.index('宝贝ID')])==item('main0'))
assert (record['入库品牌'],record['产品系列'],record['型号'])==('其他品牌','其他系列','其他名称'),record
assert item('main1') not in processed
result.update(published=len(published),workbookSheets=wb.sheetnames,downstream='published eligible records; staged rows excluded and separated in workbook')
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False));wb.close()
