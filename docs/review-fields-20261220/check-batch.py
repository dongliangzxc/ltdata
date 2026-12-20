import json
import os
from pathlib import Path
import sqlite3

out = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((out/'environment.json').read_text())
before = json.loads((out/'data-before.json').read_text())
db = Path(env['runtime'])/'main.db'
assert db.parent.name.startswith('luotu-amount-browser-')
expected = {row['id'] for row in env['ids']['rows']['main'] if row['price'] >= 180}
with sqlite3.connect(db.as_uri()+'?mode=ro', uri=True) as c:
    c.row_factory = sqlite3.Row
    now = {r['id']:dict(r) for r in c.execute('select * from match_results')}
    changed = {r['id'] for r in before['match_results'] if now[r['id']] != r}
    assert expected == changed and len(changed) == 21
    assert all(now[i]['match_status']=='confirmed' for i in changed)
    for table in ('raw_data','filtered_items'):
        assert [dict(r) for r in c.execute('select * from '+table+' order by id')] == before[table]
    result = {'confirmed': sorted(changed), 'unchanged':len(now)-len(changed),'raw_and_archive_unchanged':True}
    (out/'data-results.json').write_text(json.dumps(result, indent=2))
    print(result)
