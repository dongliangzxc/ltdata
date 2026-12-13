"""Run after browser.cjs; read-only comparison of the isolated database."""
import json, os, sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR', ROOT/'outputs/interference-ui-release-20261213/isolated'))
env=json.loads((OUT/'environment.json').read_text());before=json.loads((OUT/'data-before.json').read_text())
con=sqlite3.connect(Path(env['runtime'])/'main.db');con.row_factory=sqlite3.Row
snapshot={t:[dict(r) for r in con.execute(f'SELECT * FROM {t} ORDER BY id')] for t in before}
assert snapshot['raw_data']==before['raw_data'], 'UI operations must not alter source data'
assert len(snapshot['match_results'])==len(before['match_results']), 'Recovery does not automatically match'
for old,new in zip(before['match_results'],snapshot['match_results']):
    for key in ['id','clean_job_id','raw_data_id','model_id','match_status']:
        assert old[key]==new[key], (old['id'],key)
recovered=[env['ids']['filtered'][i] for i in [21,22]]
for row in recovered:
    fi=con.execute('SELECT * FROM filtered_items WHERE id=?',(row['id'],)).fetchone()
    assert fi['is_recovered']==1 and fi['recovered_at']
    clean=con.execute('SELECT * FROM cleaned_data WHERE raw_data_id=? AND clean_job_id=?',(row['raw_id'],env['ids']['main_job'])).fetchall()
    assert len(clean)==1 and clean[0]['is_recovered']==1
    raw=con.execute('SELECT * FROM raw_data WHERE id=?',(row['raw_id'],)).fetchone()
    for key in ['item_name','item_url','sales_qty','sales_amount','price','brand_raw','platform','month']:
        assert clean[0][key]==raw[key],key
    old=next(x for x in before['filtered_items'] if x['id']==row['id'])
    for key in ['matched_keyword','matched_reason','intervention_rule_name','created_at']:
        assert fi[key]==old[key],key
for old,new in zip(before['filtered_items'],snapshot['filtered_items']):
    if old['id'] not in [x['id'] for x in recovered]:assert old==new
assert con.execute('SELECT count(*) FROM filtered_items WHERE clean_job_id=? AND is_recovered=0',(env['ids']['main_job'],)).fetchone()[0]==23
assert con.execute('SELECT is_recovered FROM filtered_items WHERE id=?',(env['ids']['hidden_filtered'],)).fetchone()[0]==0
(OUT/'data-after.json').write_text(json.dumps(snapshot,ensure_ascii=False,indent=2))
(OUT/'data-check.json').write_text(json.dumps({'status':'passed','sourceUnchanged':True,'matchStatusRestored':True,'recoveredExactlyOnce':[r['id'] for r in recovered],'activeArchiveCount':23,'hiddenTaskUnchanged':True},ensure_ascii=False,indent=2))
print('Source unchanged, exact-once recovery values, match state, archive counts and hidden-task isolation passed')
