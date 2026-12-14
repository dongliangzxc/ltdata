"""SQL evidence after reason-filtered actions and read-only searches."""
import os,json,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/filtered-reason-20261214/browser'));env=json.loads((OUT/'environment.json').read_text());ids=env['ids'];runtime=Path(env['runtime']);assert runtime.name.startswith('luotu-filtered-recovery-');before=json.loads((OUT/'data-before.json').read_text());checks=[]
with sqlite3.connect(runtime/'main.db') as c:
 c.row_factory=sqlite3.Row
 def rows(t):return [dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')]
 def check(name,ok):checks.append({'name':name,'passed':bool(ok)});assert ok,name
 check('原始数据完整不变',rows('raw_data')==before['raw_data'])
 for old,now in zip(before['filtered_items'],rows('filtered_items')):
  check('原因与命中规则快照保留-'+str(now['id']),all(old[k]==now[k] for k in ['matched_reason','matched_keyword','intervention_rule_name','intervention_rule_id']))
 for i,item in enumerate(ids['filtered']):
  fi=c.execute('SELECT * FROM filtered_items WHERE id=?',(item['id'],)).fetchone();changed=i in [1,8,10,21,22,23]
  check('存档状态-'+str(i),fi['is_recovered']==int(changed))
  if changed:
   matched=c.execute('SELECT * FROM match_results WHERE clean_job_id=? AND raw_data_id=?',(ids['main_job'],item['raw_id'])).fetchall()
   check('唯一匹配与状态-'+str(i),len(matched)==1 and matched[0]['match_status']==('excluded' if i==22 else 'pending' if i==1 else 'matched'))
 job=c.execute('SELECT * FROM clean_jobs WHERE id=?',(ids['main_job'],)).fetchone()
 check('筛选后任务计数一致',job['row_filtered']==18 and job['row_out']==c.execute('SELECT count(*) FROM cleaned_data WHERE clean_job_id=?',(job['id'],)).fetchone()[0])
 for x in ids['manual']:check('已有人工结果保留-'+str(x['id']),dict(c.execute('SELECT * FROM match_results WHERE id=?',(x['id'],)).fetchone())==next(r for r in before['match_results'] if r['id']==x['id']))
 check('跨任务隔离',all(c.execute('SELECT is_recovered FROM filtered_items WHERE id=?',(ids[k+'_filtered'],)).fetchone()[0]==0 for k in ['hidden','busy','broken','delivery']))
 check('无自动发布',c.execute('SELECT count(*) FROM publish_jobs').fetchone()[0]==0)
(OUT/'data-results.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2));print(len(checks),'SQL assertions passed')
