"""Verify actual disposable database contents after browser actions."""
import json, sqlite3, os
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/mapping-previous-month-20261213')))
env=json.loads((OUT/'environment.json').read_text());db=sqlite3.connect(str(Path(env['runtime'])/'main.db'));db.row_factory=sqlite3.Row
checks={}
for name,job in env['jobs'].items():
 rows=[dict(r) for r in db.execute('SELECT rd.month,rd.week_of_month,mr.match_status,mr.match_source FROM match_results mr JOIN raw_data rd ON rd.id=mr.raw_data_id WHERE mr.clean_job_id=? ORDER BY rd.month',(job,))]
 expected={'november':[(202611,'url_matched')],'december':[(202612,'pending')],'mixed':[(202611,'url_matched'),(202612,'pending')],'weekly':[(202611,'url_matched')]}[name]
 assert [(r['month'],r['match_status']) for r in rows]==expected,(name,rows)
 checks[name]=rows
assert db.execute("SELECT enablement_auto FROM item_url_mappings WHERE item_id='foreign'").fetchone()[0]==1
checks['foreignUntouched']=True
if not os.environ.get('QA_ONLY'):
 imported=db.execute("SELECT data_year,data_month,enablement_auto,is_enabled FROM item_url_mappings WHERE item_id='19002'").fetchone()
 assert tuple(imported)==(2026,9,0,1),dict(imported)
 assert db.execute("SELECT count(*) FROM item_url_mappings WHERE item_id='19001'").fetchone()[0]==0
 assert db.execute("SELECT count(*) FROM item_url_mappings").fetchone()[0]==31 # 30 headphone + 1 foreign category
 assert db.execute("SELECT count(*) FROM raw_data").fetchone()[0]==5
 checks['duplicateImportManualState']={'year':2026,'month':9,'auto':False,'enabled':True}
 checks['temporaryMappingDeleted']=True
 checks['rawRowsUnchanged']=5

(OUT/'data-verification.json').write_text(json.dumps(checks,ensure_ascii=False,indent=2));print(json.dumps(checks,ensure_ascii=False))
