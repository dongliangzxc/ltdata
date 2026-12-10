import json,sqlite3,os
from pathlib import Path
root=Path(__file__).resolve().parents[2]
out=Path(os.environ.get('QA_OUTPUT_DIR',str(root/'outputs/model-series-display-20261210')))
env=json.loads((out/'environment.json').read_text());ids=env['ids']
with sqlite3.connect(Path(env['runtime'])/'main.db') as c:
    c.row_factory=sqlite3.Row
    actual={table:[dict(row) for row in c.execute(f'SELECT * FROM {table} ORDER BY id')] for table in ['models','model_specs','raw_data','match_results']}
expected={'main0':('b','confirmed'),'main1':('incomplete','model_pending'),'main2':('solar','confirmed'),'main3':('a','matched'),'main4':('other','confirmed'),'hidden0':(None,'pending')}
rows={r['id']:r for r in actual['match_results']}
for key,(model,status) in expected.items():
    r=rows[ids['rows'][key]['id']]
    assert r['model_id']==(ids['models'][model] if model else None),(key,r)
    assert r['match_status']==status,(key,r)
before=json.loads((out/'data-before.json').read_text())
for table in ['models','model_specs','raw_data']:assert actual[table]==before[table],table
assert len(actual['match_results'])==len(before['match_results'])==6
for key in ['main3','hidden0']:
    rid=ids['rows'][key]['id'];assert rows[rid]==next(r for r in before['match_results'] if r['id']==rid),key
(out/'data-after.json').write_text(json.dumps(actual,ensure_ascii=False,indent=2))
print('SQL verification passed: 4 intended record transitions; model/spec/raw data unchanged; unrelated matched and unauthorized pending rows unchanged; no inserts/deletes.')
