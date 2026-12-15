"""Verify persisted business data, not only UI/order responses."""
import os,json,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/sales-amount-sort-20261214/browser-verified'))
env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];runtime=Path(env['runtime']);assert runtime.name.startswith('luotu-amount-browser-')
before=json.loads((OUT/'data-before.json').read_text());checks=[]
def check(name,ok):
 checks.append({'name':name,'passed':bool(ok)})
 (OUT/'data-results.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2))
 assert ok,name
with sqlite3.connect(runtime/'main.db') as c:
 c.row_factory=sqlite3.Row
 def rows(t):return [dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')]
 check('所有商品原始销量价格销售额逐字不变',rows('raw_data')==before['raw_data'])
 now={r['id']:r for r in rows('cleaned_data')}
 for r in before['cleaned_data']:check('已有清洗金额及修正值保留-'+str(r['id']),r==now[r['id']])
 after={r['id']:r for r in rows('match_results')}
 for item in ids['rows']['main']:check('主任务忽略恢复后回原待确认-'+str(item['id']),after[item['id']]['match_status']=='pending')
 for mid in ids['batch']:check('筛选批量确认状态-'+str(mid),after[mid]['match_status']=='confirmed')
 for key in ['other','hidden']:
  for old in before['match_results']:
   if old['clean_job_id']==ids[key+'_job']:check('其他任务完整保留-'+str(old['id']),old==after[old['id']])
 archive={r['id']:r for r in rows('filtered_items')}
 for index,item in enumerate(ids['archive']):
  old=next(r for r in before['filtered_items'] if r['id']==item['id']);new=archive[item['id']]
  check('干扰档案恢复状态-'+str(index),new['is_recovered']==int(index==4))
  check('干扰原因快照保留-'+str(index),all(old[k]==new[k] for k in ['matched_reason','matched_keyword','intervention_rule_name','raw_data_id','clean_job_id']))
 restored=c.execute('SELECT * FROM cleaned_data WHERE raw_data_id=? AND clean_job_id=?',(ids['archive'][4]['raw_id'],ids['main_job'])).fetchall()
 check('恢复只新增唯一清洗行且保留负销售额',len(restored)==1 and restored[0]['sales_amount']==-2.5)
 matches=c.execute('SELECT * FROM match_results WHERE raw_data_id=? AND clean_job_id=?',(ids['archive'][4]['raw_id'],ids['main_job'])).fetchall()
 check('恢复唯一匹配结果',len(matches)==1 and matches[0]['match_status']=='matched')
 job=c.execute('SELECT * FROM clean_jobs WHERE id=?',(ids['main_job'],)).fetchone()
 check('任务过滤计数一致',job['row_filtered']==25)
 check('任务清洗计数一致',job['row_out']==c.execute('SELECT count(*) FROM cleaned_data WHERE clean_job_id=?',(ids['main_job'],)).fetchone()[0])
 check('没有自动发布',c.execute('SELECT count(*) FROM publish_jobs').fetchone()[0]==0)
print(len(checks),'SQL checks passed')
