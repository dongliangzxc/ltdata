"""Read only the browser-created independent SQLite database."""
import os,json,sqlite3
from pathlib import Path
O=Path(os.environ['QA_OUTPUT_DIR']);env=json.loads((O/'environment.json').read_text());c=sqlite3.connect(str(Path(env['runtime'])/'main.db'));checks=[]
def passed(name):checks.append(name)
rows=c.execute("SELECT data_year,data_month,model_id,enablement_auto FROM item_url_mappings WHERE item_id='19500' ORDER BY data_month").fetchall()
assert rows==[(2026,5,env['version_models']['may'],1),(2026,8,env['version_models']['august'],1)];passed('同链接8月和5月映射均保存，同月重传无重复')
for name,key in [('september','august'),('june','may'),('fallback','may')]:
 row=c.execute('SELECT mr.match_status,mr.model_id,rd.month FROM match_results mr JOIN raw_data rd ON rd.id=mr.raw_data_id WHERE mr.clean_job_id=?',(env['version_jobs'][name],)).fetchone();assert row[0]=='url_matched' and row[1]==env['version_models'][key],row
passed('先9月再6月再9月，实际结果型号各自正确；兜底回归最终恢复')
versions=c.execute("SELECT data_month,enablement_auto,is_enabled FROM item_url_mappings WHERE item_id='19002' ORDER BY data_month").fetchall();assert versions==[(9,1,1),(10,0,1)];passed('9月新版本自动、10月同月重传保留人工状态')
assert c.execute("SELECT COUNT(*) FROM item_url_mappings WHERE item_id='19001'").fetchone()[0]==0;passed('仅删除临时19001，其他月记录保留')
assert c.execute("SELECT COUNT(*) FROM item_url_mappings WHERE item_id='19510'").fetchone()[0]==1;passed('删除临时上月版本后，无月份原版本仍在且可兜底')
for name,statuses in [('november',[(202611,'url_matched')]),('december',[(202612,'pending')]),('weekly',[(202611,'url_matched')]),('mixed',[(202611,'url_matched'),(202612,'pending')])]:
 actual=c.execute('SELECT rd.month,mr.match_status FROM match_results mr JOIN raw_data rd ON rd.id=mr.raw_data_id WHERE mr.clean_job_id=? ORDER BY rd.month',(env['jobs'][name],)).fetchall();assert actual==statuses,(name,actual)
passed('原月/周/混合月任务结果保持')
rows=c.execute("SELECT data_month,model_id,enablement_auto,is_enabled FROM item_url_mappings WHERE item_id='19520' ORDER BY data_month").fetchall();assert rows==[(6,env['batch_model'],1,1),(9,env['batch_model'],0,0)];passed('真实一键确认逐条按6月/9月沉淀，保留9月原禁用')
(O/'data-verification.json').write_text(json.dumps({'all_passed':True,'checks':checks},ensure_ascii=False,indent=2));print('PASS',len(checks),'independent database verification groups')
