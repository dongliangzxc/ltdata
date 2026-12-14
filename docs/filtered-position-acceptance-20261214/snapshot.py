"""Baseline immediately before the new filtered recovery scenarios."""
from pathlib import Path
import json,sqlite3,os
OUT=Path(os.environ['QA_OUTPUT_DIR']);env=json.loads((OUT/'environment.json').read_text());snapshot={}
for database,tables in [('main',['raw_data','filtered_items','cleaned_data','match_results','models','model_specs','metadata_specs','item_url_mappings']),('analytics',['published_items','published_item_specs'])]:
 with sqlite3.connect(Path(env['runtime'])/(database+'.db')) as db:
  db.row_factory=sqlite3.Row
  for table in tables:snapshot[database+'.'+table]=[dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]
(OUT/'before-filtered.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2));print('Saved real SQL baseline after ordinary review regression')
