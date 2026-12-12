"""Compare persisted raw identity and currencies before/after browser actions."""
import json, os, sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/overseas-country-name-20261212'))
env=json.loads((OUT/'environment.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as c:
 c.row_factory=sqlite3.Row
 after={table:[dict(r) for r in c.execute(f'SELECT * FROM {table} ORDER BY id')] for table in ['countries','exchange_rates','raw_data','cleaned_data','match_results','filtered_items']}
(OUT/'data-after.json').write_text(json.dumps(after,ensure_ascii=False,indent=2))
before=json.loads((OUT/'data-before.json').read_text())
for table in ['countries','exchange_rates','raw_data','cleaned_data','filtered_items']:
 assert after[table]==before[table],f'Unexpected write to {table}'
assert len(after['match_results'])==len(before['match_results'])
for a,b in zip(after['match_results'],before['match_results']):
 for key in ['id','clean_job_id','raw_data_id','model_id','match_status']:
  assert a[key]==b[key],f'Unexpected {key} on {a["id"]}'
result={'unchanged_tables':['countries','exchange_rates','raw_data','cleaned_data','filtered_items'],'match_identity_model_status_unchanged':True,'rows':len(after['raw_data'])}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False))
