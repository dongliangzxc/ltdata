"""Verify real isolated database + exported excluded sheet after browser.cjs."""
import json, os, sqlite3
from pathlib import Path
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/filtered-actions-20261214'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];runtime=Path(env['runtime'])
assert runtime.name.startswith('luotu-filtered-recovery-')
c=sqlite3.connect(runtime/'main.db');c.row_factory=sqlite3.Row
before=json.loads((OUT/'data-before.json').read_text());checks=[]
def rows(table):return [dict(x) for x in c.execute(f'SELECT * FROM {table} ORDER BY id')]
def check(name,condition,details=None):
    checks.append({'name':name,'passed':bool(condition),'details':details})
    assert condition,name
check('原始业务字段不变',rows('raw_data')==before['raw_data'])
for i in [0,1,2,20,21,22,23]:
    f=ids['filtered'][i]
    clean=c.execute('SELECT * FROM cleaned_data WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],f['raw_id'])).fetchall()
    mr=c.execute('SELECT * FROM match_results WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],f['raw_id'])).fetchall()
    check(f'{i}清洗匹配唯一',len(clean)==len(mr)==1)
    check(f'{i}存档移出',c.execute('SELECT is_recovered FROM filtered_items WHERE id=?',(f['id'],)).fetchone()[0]==1)
    check(f'{i}原始销量及周度保留',clean[0]['sales_qty']==next(x for x in before['raw_data'] if x['id']==f['raw_id'])['sales_qty'] and clean[0]['week']=='2026-W50')
    if i not in [1,2]:check(f'{i}匹配或撤销后状态',mr[0]['match_status']=='matched')
for key in ['main','hidden','busy','broken','delivery']:
    job=c.execute('SELECT * FROM clean_jobs WHERE id=?',(ids[key+'_job'],)).fetchone()
    active=c.execute('SELECT count(*) FROM filtered_items WHERE clean_job_id=? AND is_recovered=0',(job['id'],)).fetchone()[0]
    cleaned=c.execute('SELECT count(*) FROM cleaned_data WHERE clean_job_id=?',(job['id'],)).fetchone()[0]
    check(key+'任务计数一致',job['row_filtered']==active and job['row_out']==cleaned)
for x in ids['manual']:
    mr=dict(c.execute('SELECT * FROM match_results WHERE id=?',(x['id'],)).fetchone())
    check('原人工状态不变'+str(x['id']),mr==next(r for r in before['match_results'] if r['id']==x['id']))
check('人工属性及扩展字段均保留',all(any(a==b for a in rows('match_result_attrs')) for b in before['match_result_attrs']) and rows('match_result_extra_values')==before['match_result_extra_values'])
check('过滤原因保留',all((r['matched_keyword'],r['matched_reason'])==(before['filtered_items'][r['id']-1]['matched_keyword'],before['filtered_items'][r['id']-1]['matched_reason']) for r in rows('filtered_items')))
for key in ['hidden','busy','broken']:
    check(key+'未被越权或失败请求修改',c.execute('SELECT is_recovered FROM filtered_items WHERE id=?',(ids[key+'_filtered'],)).fetchone()[0]==0)
check('没有自动发布',len(rows('publish_jobs'))==0)
ex=rows('item_exclusions')
check('撤销删除主任务沉淀且仅保留交付任务排除',len(ex)==1 and ex[0]['item_name']=='RESTORE-delivery' and ex[0]['category_code']=='camera')
mr=c.execute('SELECT * FROM match_results WHERE clean_job_id=?',(ids['delivery_job'],)).fetchone()
check('交付商品已排除且有撤销前态',mr['match_status']=='excluded' and mr['prev_match_status']=='matched' and mr['model_id'] is None)
wb=load_workbook(OUT/'excluded-delivery.xlsx',data_only=True)
found=[(s.title,list(row)) for s in wb for row in s.iter_rows(values_only=True) if 'RESTORE-delivery' in row]
check('真实下载中排除商品唯一',len(found)==1,found)
check('商品位于已排除sheet',len(found)==1 and '排除' in found[0][0])
check('导出原数量金额',10 in found[0][1] and 200 in found[0][1])
(OUT/'data-check.json').write_text(json.dumps({'checks':checks,'passed':len(checks),'after':{t:rows(t) for t in ['clean_jobs','filtered_items','cleaned_data','match_results','item_exclusions']}},ensure_ascii=False,indent=2))
print(f'{len(checks)} database/file checks passed')
