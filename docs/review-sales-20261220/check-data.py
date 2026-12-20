import json
import os
from pathlib import Path
import sqlite3

out = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((out/'environment.json').read_text())
before = json.loads((out/'data-before.json').read_text())
db = Path(env['runtime'])/'main.db'
assert db.parent.name.startswith('luotu-amount-browser-')
job = env['ids']['main_job']
checks = {}

def verify(name, actual, expected):
    checks[name] = {'actual': actual, 'expected': expected}
    (out/'data-results.json').write_text(json.dumps(checks, ensure_ascii=False, indent=2))
    assert actual == expected, (name, actual, expected)

with sqlite3.connect(db.as_uri()+'?mode=ro', uri=True) as c:
    c.row_factory = sqlite3.Row
    raw = [dict(row) for row in c.execute('select * from raw_data order by id')]
    verify('所有原始商品与操作前逐字段相同', raw == before['raw_data'], True)
    quantities = {row['id']: row['sales_qty'] for row in raw}
    pending = [r for r in before['match_results'] if r['clean_job_id']==job and r['match_status']=='pending']
    verify('原库第一页面20条', sum(quantities[r['raw_data_id']] for r in pending[:20]), 1810)
    verify('原库待确认全部26条', sum(quantities[r['raw_data_id']] for r in pending), 2275)
    current = {r['id']:dict(r) for r in c.execute('select * from match_results')}
    verify('其他任务不变', all(current[r['id']]==r for r in before['match_results'] if r['clean_job_id']!=job), True)
    states = {r[0]:[r[1],r[2]] for r in c.execute('''
        select m.match_status, count(*),sum(r.sales_qty)
        from match_results m join raw_data r on m.raw_data_id=r.id
        where m.clean_job_id=? group by m.match_status''', (job,))}
    verify('忽略后恢复并从干扰项恢复一条', states, {'pending':[26,2275], 'text_only':[3,297], 'matched':[1,100]})
    verify('存档剩余条数与销量', list(c.execute('''
        select count(*),sum(r.sales_qty) from filtered_items f join raw_data r
        on f.raw_data_id=r.id where f.clean_job_id=? and f.is_recovered=0''', (job,)).fetchone()), [25,2175])
    verify('无额外发布', c.execute('select count(*) from publish_jobs').fetchone()[0], 0)
print(len(checks), 'SQL checks passed')
