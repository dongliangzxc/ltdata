"""Independent persisted SQL checks after real browser actions."""
import json,sqlite3,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/recent-model-20261212'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];before=json.loads((OUT/'data-before.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 rows={r['id']:dict(r) for r in db.execute('SELECT * FROM match_results')}
 original={r['id']:r for r in before['match_results']}
 def record(key):return rows[ids['rows'][key]['id']]
 def assert_record(key,model,status):
  r=record(key);assert r['model_id']==ids['models'][model] and r['match_status']==status,(key,r)
 assert_record('main0','other','confirmed');assert_record('main1','incomplete','model_pending');assert_record('main2','normal','model_pending');assert_record('main3','normal','confirmed');assert_record('main6','other','confirmed');assert_record('main10','normal','confirmed')
 for key in ['main11','main12','main13']:assert_record(key,'normal','confirmed')
 assert_record('recent0','solar','confirmed');assert_record('recent1','solar','confirmed');assert_record('recent2','other','confirmed');assert_record('recent3','incomplete','model_pending');assert_record('recent5','a','confirmed');assert_record('recent24','no_series','confirmed')
 for i in [4]+list(range(6,24)):
  r=record('recent'+str(i));assert r==original[r['id']],f'recent{i} unexpectedly changed'
 hidden=record('hidden0');assert hidden==original[hidden['id']],'hidden task changed'
 for key in ['main4','main7','main8','main9']:
  r=record(key);assert r==original[r['id']],f'{key} unexpectedly changed'
 mappings={r['item_id']:dict(r) for r in db.execute('SELECT * FROM item_url_mappings')}
 raw={r['id']:r for r in before['raw_data']}
 def item(key):return raw[ids['rows'][key]['raw_id']]['item_id']
 for key,model in [('main0','other'),('main3','normal'),('main6','other'),('main10','normal'),('main11','normal'),('main12','normal'),('main13','normal'),('recent0','solar'),('recent1','solar'),('recent2','other'),('recent5','a'),('recent24','no_series')]:assert mappings[item(key)]['model_id']==ids['models'][model]
 assert item('recent3') not in mappings,'incomplete recent model must not publish URL mapping'
 assert item('main1') not in mappings,'incomplete selection must not publish URL mapping'
 assert mappings[item('main2')]['model_id']==ids['models']['a'],'revert and staged assignment must retain existing URL mapping'
 for table in ['model_specs','metadata_specs']:
  assert [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]==before[table],f'{table} changed'
 # Only the new model's empty identity is created; existing model data stays intact.
 assert [dict(r) for r in db.execute('SELECT * FROM models WHERE id <= ? ORDER BY id',(max(r['id'] for r in before['models']),))]==before['models']
 result={'persisted_rows':len(rows),'checks':['single full/incomplete save','batch confirmation','revert snapshot','limited user save','hidden task unchanged','untouched existing states','full-only URL mapping updates','revert mapping retention','shared specs and metadata unchanged','existing models unchanged'],'status':'passed'}
 (OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
 print(json.dumps(result,ensure_ascii=False))
