"""Check actual disposable SQL data after the browser acceptance sequence."""
from pathlib import Path
import json,sqlite3,os
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/filtered-recovery-20261214'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];runtime=Path(env['runtime']);assert runtime.name.startswith('luotu-filtered-recovery-')
before=json.loads((OUT/'data-before.json').read_text())
c=sqlite3.connect(runtime/'main.db');c.row_factory=sqlite3.Row
def allrows(table):return [dict(r) for r in c.execute(f'SELECT * FROM {table} ORDER BY id')]
checks=[]
def check(name,condition,details=None):
    checks.append({'name':name,'passed':bool(condition),'details':details});assert condition,name
check('原始业务字段逐字不变',allrows('raw_data')==before['raw_data'])
for i in range(9):
    f=ids['filtered'][i];fi=c.execute('SELECT * FROM filtered_items WHERE id=?',(f['id'],)).fetchone()
    clean=c.execute('SELECT * FROM cleaned_data WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],f['raw_id'])).fetchall()
    mr=c.execute('SELECT * FROM match_results WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],f['raw_id'])).fetchall()
    check(f'恢复{i}清洗与匹配唯一且存档恢复',fi['is_recovered']==1 and len(clean)==len(mr)==1)
    if i!=4:
        check(f'恢复{i}保留周度及修正数值',clean[0]['week']=='2026-W50' and clean[0]['week_of_month']==2 and clean[0]['category_lv0']=='数码' and clean[0]['sales_qty']==clean[0]['corrected_sales_qty'])
    else:check('复用旧清洗记录保留人工修正',clean[0]['corrected_sales_qty']==22)
    if i not in [1,2,3]:
        check(f'恢复{i}真实属性匹配',c.execute('SELECT count(*) FROM match_result_attrs WHERE match_result_id=? AND attr_name=? AND attr_value=?',(mr[0]['id'],'使用环境','室内')).fetchone()[0]==1)
        check(f'恢复{i}真实价格审核',mr[0]['price_flag'] is not None, mr[0]['price_flag'])
job=c.execute('SELECT * FROM clean_jobs WHERE id=?',(ids['main_job'],)).fetchone()
active=c.execute('SELECT count(*) FROM filtered_items WHERE clean_job_id=? AND is_recovered=0',(job['id'],)).fetchone()[0]
clean_count=c.execute('SELECT count(*) FROM cleaned_data WHERE clean_job_id=?',(job['id'],)).fetchone()[0]
check('任务清洗和过滤计数一致',job['row_out']==clean_count and job['row_filtered']==active,dict(row_out=job['row_out'],row_filtered=job['row_filtered'],actual_clean=clean_count,actual_active=active))
check('存档原因和命中规则全部保留',all((r['matched_keyword'],r['matched_reason'])==(before['filtered_items'][r['id']-1]['matched_keyword'],before['filtered_items'][r['id']-1]['matched_reason']) for r in allrows('filtered_items')))
for key in ['hidden','busy','broken']:
    check(key+'任务存档保持未恢复',c.execute('SELECT is_recovered FROM filtered_items WHERE id=?',(ids[key+'_filtered'],)).fetchone()[0]==0)
check('恢复后的新增分发已完成清洗匹配',c.execute('SELECT count(*) FROM match_results WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],ids['appended_raw'])).fetchone()[0]==1)
check('旧版缺失匹配已由worker补齐',c.execute('SELECT count(*) FROM match_results WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],ids['legacy_raw'])).fetchone()[0]==1)
check('原人工确认商品未被改写',dict(c.execute('SELECT * FROM match_results WHERE id=?',(ids['manual'][0]['id'],)).fetchone())==before['match_results'][0])
for x in ids['manual']:
    check('人工扩展字段保留'+str(x['id']),c.execute('SELECT field_value FROM match_result_extra_values WHERE match_result_id=?',(x['id'],)).fetchone()[0]=='人工保留')
check('主任务无自动发布',c.execute('SELECT count(*) FROM publish_jobs WHERE clean_job_id=?',(ids['main_job'],)).fetchone()[0]==0)
check('仅手动发布了独立验收任务',c.execute('SELECT count(*) FROM publish_jobs').fetchone()[0]==1)
with sqlite3.connect(runtime/'analytics.db') as a:
    a.row_factory=sqlite3.Row
    published=a.execute('SELECT * FROM published_items').fetchall()
    check('分析库只有手动发布的恢复商品',len(published)==1 and published[0]['clean_job_id']==ids['delivery_job'] and published[0]['item_name']=='RESTORE-delivery')
    check('发布数量金额一致',published[0]['sales_qty']==10 and float(published[0]['sales_amount'])==200)
from openpyxl import load_workbook
wb=load_workbook(OUT/'restored-delivery.xlsx',data_only=True)
export_rows=[list(row) for sheet in wb for row in sheet.iter_rows(values_only=True) if any(value=='RESTORE-delivery' for value in row)]
check('实际下载包含且仅包含一条恢复商品',len(export_rows)==1,export_rows)
check('导出包含原始数量金额',10 in export_rows[0] and 200 in export_rows[0])
result={'checks':checks,'passed':len(checks),'after':{t:allrows(t) for t in ['clean_jobs','cleaned_data','filtered_items','match_results','match_result_attrs','clean_task_runs']}}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(f'{len(checks)} database checks passed')
