"""Read only the disposable acceptance database named in environment.json."""
import json
import os
import sqlite3
from pathlib import Path

root = Path(__file__).resolve().parents[2]
out = Path(os.environ.get('QA_OUTPUT_DIR', str(root / 'outputs/spec-order-20261212')))
env = json.loads((out/'environment.json').read_text())
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
    snapshot = {}
    for table, columns in {
        'metadata_specs': 'id,category_code,spec_name,sort_order,spec_type,spec_values,required',
        'model_specs': 'id,model_id,spec_name,spec_value',
        'match_results': 'id,clean_job_id,model_id,match_status',
    }.items():
        cursor = db.execute(f'SELECT {columns} FROM {table} ORDER BY id')
        snapshot[table] = [dict(zip([c[0] for c in cursor.description], row)) for row in cursor]
print(json.dumps(snapshot,ensure_ascii=False,indent=2))
