"""Compare the full disposable fixture to its snapshot after the single-row round trip."""
from pathlib import Path
import os,json,sqlite3
out = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((out/'environment.json').read_text())
target = env['ids']['matched'][0]
before = json.loads((out/'data-before.json').read_text())
report = {}
with sqlite3.connect(Path(env['runtime'])/'main.db') as db:
    db.row_factory = sqlite3.Row
    for table in ('raw_data','cleaned_data','filtered_items','clean_jobs','match_results'):
        rows = [dict(r) for r in db.execute(f'SELECT * FROM {table} ORDER BY id')]
        assert len(rows) == len(before[table])
        for old,new in zip(before[table], rows):
            changes = [k for k in old if old[k]!=new[k]]
            if table=='clean_jobs' and old['id']==env['ids']['main_job']:
                assert not set(changes)-{'updated_at'}, changes
                report['jobFieldsChanged'] = changes
                continue
            if table=='match_results' and old['id']==target:
                assert not set(changes)-{'updated_at'}, changes
                report['restored'] = {'id':target,'status':new['match_status'],'fieldsChanged':changes}
            else:
                assert not changes,(table,old['id'],changes)
        report[table] = len(rows)
assert report['restored']['status']=='matched'
(out/'data-results.json').write_text(json.dumps(report,indent=2))
print(report)
