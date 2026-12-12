"""Independently verify persisted states and unrelated records after browser acceptance."""
import json,sqlite3,os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/review-search-counts-20261212'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];before=json.loads((OUT/'data-before.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 rows={r['id']:dict(r) for r in db.execute('SELECT * FROM match_results')}
 original={r['id']:r for r in before['match_results']}
 def record(key):return rows[ids['rows'][key]['id']]
 for key,status in [('main0','excluded'),('main1','confirmed'),('main2','confirmed'),('main3','confirmed'),('main6','confirmed'),('main10','confirmed'),('main11','confirmed'),('main12','confirmed'),('main13','ignored'),('main15','excluded')]:
  assert record(key)['match_status']==status,(key,record(key))
 for key in ['hidden0','main4','main5','main7','main8','main9']:
  r=record(key);assert r==original[r['id']],f'{key} unexpectedly changed'
 assert record('main3')['model_id']==ids['models']['other']
 assert record('main1')['model_id']==ids['models']['normal']
 mappings={r['item_id']:dict(r) for r in db.execute('SELECT * FROM item_url_mappings')}
 raw={r['id']:r for r in before['raw_data']}
 def item(key):return raw[ids['rows'][key]['raw_id']]['item_id']
 for key,model in [('main1','normal'),('main2','a'),('main3','other'),('main6','normal'),('main10','normal'),('main11','normal'),('main12','normal')]:
  assert mappings[item(key)]['model_id']==ids['models'][model],key
 for key in ['main0','main13','main14','main15','hidden0']:assert item(key) not in mappings,key
 for table in ['models','model_specs','metadata_specs','raw_data','filtered_items']:
  assert [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]==before[table],f'{table} changed'
 attrs=[dict(r) for r in db.execute('SELECT * FROM match_result_attrs ORDER BY id')]
 assert attrs==[r for r in before['match_result_attrs'] if r['match_result_id']!=ids['rows']['main3']['id']], 'model correction must clear obsolete automatic attributes only'
 counts=dict(db.execute('SELECT match_status,count(*) FROM match_results WHERE clean_job_id=? GROUP BY match_status',(ids['main_job'],)).fetchall())
 browser=json.loads((OUT/'browser-results.json').read_text())
 model_view=next(x for x in browser['checks'] if x['name'].startswith('B10'))
 assert model_view['evidence']['confirmed']==counts['confirmed']
 (OUT/'data-after.json').write_text(json.dumps({'match_results':list(rows.values()),'url_mappings':list(mappings.values()),'status_counts':counts},ensure_ascii=False,indent=2))
 result={'status':'passed','rows':len(rows),'checks':['single ignore/exclude/revert','full/incomplete model selection','same-title and batch confirmations','batch ignore/restore/exclude','series scope change','advanced-filter mutation','model-view confirmation','cross-task and unrelated-row isolation','confirmed URL mappings and excluded/ignored mapping absence','obsolete automatic attributes cleared on model correction','raw/model/spec/metadata/filter archive unchanged']}
 (OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps(result,ensure_ascii=False))
