"""Check final persisted states independently from the browser and HTTP responses."""
import json
import os
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get('QA_OUTPUT_DIR', ROOT / 'outputs/clean-multi-search-20261213'))
env = json.loads((OUT / 'environment.json').read_text())
before = json.loads((OUT / 'data-before.json').read_text())
with sqlite3.connect(Path(env['runtime']) / 'main.db') as db:
    db.row_factory = sqlite3.Row
    after = {table: [dict(row) for row in db.execute(f'SELECT * FROM {table} ORDER BY id')] for table in before}
    for table in ['models', 'model_specs', 'metadata_specs', 'raw_data', 'match_result_attrs', 'filtered_items']:
        assert before[table] == after[table], table
    for a, b in zip(before['match_results'], after['match_results']):
        for field in ['id', 'clean_job_id', 'raw_data_id', 'model_id', 'match_status', 'brand_identified']:
            assert a[field] == b[field], (a['id'], field, a[field], b[field])
    # The hidden task must not have even its audit/timestamp fields changed.
    hidden = env['ids']['rows']['hidden0']['id']
    assert next(r for r in before['match_results'] if r['id'] == hidden) == next(r for r in after['match_results'] if r['id'] == hidden)
    mappings = [dict(row) for row in db.execute('SELECT * FROM item_url_mappings ORDER BY id')]
    if (OUT / 'browser-results.json').exists():
        # Existing revert semantics retain learned URL mappings after confirmation.
        expected_items = {env['ids']['rows'][key]['item_id'] for key in ['main1', 'main10']}
        assert {r['item_id'] for r in mappings} == expected_items
        assert all(r['model_id'] == env['ids']['models']['normal'] for r in mappings)
    else:
        assert mappings == [], 'Search-only archive acceptance must not create mappings'
    result = {'status': 'passed', 'rows': len(after['match_results']),
              'checks': ['all row statuses/models restored after OR batch ignore/restore/confirm and single exclude/revert',
                         'hidden task including timestamps unchanged', 'raw/model/spec/metadata/attributes/filter archive unchanged'],
              'mappings_after_revert': mappings}
    (OUT / 'data-after.json').write_text(json.dumps(after, ensure_ascii=False, indent=2))
    (OUT / 'data-check.json').write_text(json.dumps(result, ensure_ascii=False, indent=2))
    print(json.dumps(result, ensure_ascii=False))
