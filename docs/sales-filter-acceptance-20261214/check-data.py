from pathlib import Path
import json,sqlite3,os
from openpyxl import load_workbook
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/sales-filter-20261214'))).resolve()
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];before=json.loads((OUT/'data-before.json').read_text());checks=[]
def check(name,value):
    checks.append({'name':name,'passed':bool(value)})
    assert value,name
with sqlite3.connect(Path(env['runtime'])/'main.db') as c:
    c.row_factory=sqlite3.Row
    rows=lambda table:[dict(x) for x in c.execute(f'SELECT * FROM {table} ORDER BY id')]
    after={table:rows(table) for table in before}
    check('原始数据全字段逐行不变',after['raw_data']==before['raw_data'])
    for table in ['cleaned_data','filtered_items','match_results','clean_jobs']:
        key='id' if table=='clean_jobs' else 'clean_job_id'
        check('其他品类任务不变:'+table,[x for x in after[table] if x.get(key)==ids['hidden_job']]==[x for x in before[table] if x.get(key)==ids['hidden_job']])
    main=ids['main_job']
    for suffix,status in [('CONFIRMED','confirmed'),('IGNORED','ignored'),('EXCLUDED','excluded')]:
        raw_id=ids['rows']['main-'+suffix]['raw_id']
        mr=c.execute('SELECT * FROM match_results WHERE clean_job_id=? AND raw_data_id=?',(main,raw_id)).fetchone()
        check('人工状态/备注保留:'+status,mr['match_status']==status and mr['review_note']=='保留人工备注')
    check('重跑后自动属性按当前规则重算（本环境无属性规则）',c.execute('SELECT count(*) FROM match_result_attrs').fetchone()[0]==0)
    for key,expected in [('main',(8,6,2)),('related',(2,1,1)),('hidden',(2,1,1))]:
        check('任务计数:'+key,tuple(c.execute('SELECT row_in,row_out,row_filtered FROM clean_jobs WHERE id=?',(ids[key+'_job'],)).fetchone())==expected)
    zero_ids={ids['rows']['main-'+suffix]['raw_id'] for suffix in ['ZERO','ZERO-WEEK']}
    archived=c.execute('SELECT * FROM filtered_items WHERE clean_job_id=? AND is_recovered=0',(main,)).fetchall()
    check('主任务仅两条零销量存档',{x['raw_data_id'] for x in archived}==zero_ids)
    check('每条存档规则及原因包含销量',all(x['intervention_rule_name']=='销量为0过滤' and '销量 = 0' in x['matched_reason'] for x in archived))
    check('零销量无剩余匹配结果',not any(x['raw_data_id'] in zero_ids for x in c.execute('SELECT raw_data_id FROM match_results WHERE clean_job_id=?',(main,))))
    check('空值商品保留',c.execute('SELECT count(*) FROM cleaned_data WHERE clean_job_id=? AND raw_data_id=?',(main,ids['rows']['main-MISSING']['raw_id'])).fetchone()[0]==1)
    check('越权请求未创建禁止规则',c.execute("SELECT count(*) FROM intervention_rules WHERE name='禁止'").fetchone()[0]==0)
    check('旧规则条件未改',next(x for x in after['intervention_rules'] if x['id']==ids['old_rule'])['conditions']==next(x for x in before['intervention_rules'] if x['id']==ids['old_rule'])['conditions'])
    check('其他品类规则未被越权停用',next(x for x in after['intervention_rules'] if x['id']==ids['hidden_rule'])['is_active']==1)
    check('唯一手动发布任务',c.execute('SELECT count(*) FROM publish_jobs').fetchone()[0]==1)
    (OUT/'data-after.json').write_text(json.dumps(after,ensure_ascii=False,indent=2))
with sqlite3.connect(Path(env['runtime'])/'analytics.db') as c:
    c.row_factory=sqlite3.Row
    published=[dict(x) for x in c.execute('SELECT * FROM published_items')]
    check('分析库只发布有效四条',len(published)==4)
    check('分析库不含零销量过滤商品',not any(x.get('item_id') in {raw['item_id'] for raw in before['raw_data'] if raw['id'] in zero_ids} for x in published))
    (OUT/'published-data.json').write_text(json.dumps(published,ensure_ascii=False,indent=2))
wb=load_workbook(OUT/'sales-filter-export.xlsx',read_only=True,data_only=True)
check('下载存在干扰项工作表','干扰项过滤' in wb.sheetnames)
filtered=list(wb['干扰项过滤'].values)
check('导出干扰项两行',len(filtered)==3)
headers=list(filtered[0]);sales_col=headers.index('销量')
check('导出干扰项销量均为0',all(r[sales_col]==0 for r in filtered[1:]))
check('导出干扰项原因保留',all('销量 = 0' in str(r) for r in filtered[1:]))
for name in ['电子纸-已处理','已排除','已忽略']:
    check('相关导出工作表存在:'+name,name in wb.sheetnames)
check('导出处理四行',len(list(wb['电子纸-已处理'].values))==5)
check('导出排除忽略各一行',len(list(wb['已排除'].values))==2 and len(list(wb['已忽略'].values))==2)
check('下载手册逐字一致',(OUT/'downloaded-manual.md').read_text()==(ROOT/'docs/使用手册.md').read_text())
(OUT/'data-check.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'sheets':wb.sheetnames},ensure_ascii=False,indent=2))
print(f'{len(checks)} SQL / file checks passed')
