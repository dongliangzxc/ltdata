"""Independent SQL check after browser actions; requires its disposable environment."""
import json,os,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-series-filter-20261210'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];before=json.loads((OUT/'data-before.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
 db.row_factory=sqlite3.Row
 after={t:[dict(r) for r in db.execute(f'SELECT * FROM {t} ORDER BY id')] for t in before}
 for t in ['models','model_specs','metadata_specs','raw_data','match_result_attrs','filtered_items']:
  assert before[t]==after[t], t+' should not change'
 expected={ids['rows'][k]['id'] for k in ['main0',*[f'main{i}' for i in range(10,31)]]}
 restored={ids['rows'][k]['id'] for k in ['main5','main6']}
 a={r['id']:r for r in after['match_results']}
 for r in before['match_results']:
  actual=a[r['id']]
  if r['id'] in expected:
   assert actual['model_id']==ids['models']['solar'] and actual['match_status']=='confirmed'
  elif r['id'] in restored:
   assert actual['model_id']==r['model_id'] and actual['match_status']==r['match_status']
  else:assert actual==r, f"unrelated match {r['id']} changed"
 mappings=[dict(r) for r in db.execute('SELECT * FROM item_url_mappings ORDER BY id')]
 expected_raws={r['raw_data_id'] for r in after['match_results'] if r['id'] in expected}
 expected_items={r['item_id'] for r in after['raw_data'] if r['id'] in expected_raws}
 assert {r['item_id'] for r in mappings}==expected_items
 assert all(r['model_id']==ids['models']['solar'] and r['platform']=='jd' for r in mappings)
 (OUT/'url-mapping-verification.json').write_text(json.dumps({'count':len(mappings),'expected_item_ids':sorted(expected_items),'rows':mappings},ensure_ascii=False,indent=2))
 (OUT/'data-after.json').write_text(json.dumps(after,ensure_ascii=False,indent=2))
result={'batch_confirmed':len(expected),'ignored_restored_and_excluded_reverted':len(restored),'unrelated_matches_exact':len(a)-len(expected)-len(restored),'models_metadata_raw_attrs_filtered_exact':True,'hidden_job_exact':True,'url_mappings':len(mappings)}
(OUT/'data-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(result)
