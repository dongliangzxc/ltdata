"""Additional disposable fixtures; refuse any database outside this acceptance runtime."""
from pathlib import Path
import json,sqlite3,tempfile
out=Path(__file__).resolve().parent;env=json.loads((out/'environment.json').read_text());runtime=Path(env['runtime']).resolve()
assert str(runtime).startswith(str(Path(tempfile.gettempdir()).resolve())) and runtime.name.startswith('luotu-')
db=sqlite3.connect(runtime/'main.db');db.row_factory=sqlite3.Row

def clone(table,source,changes):
    row=dict(db.execute(f'SELECT * FROM {table} WHERE id=?',(source,)).fetchone());row.pop('id');row.update(changes)
    keys=list(row);cur=db.execute('INSERT INTO '+table+' ('+','.join(keys)+') VALUES ('+','.join('?' for _ in keys)+')',list(row.values()));return cur.lastrowid
job=clone('clean_jobs',env['ids']['ai']['job'],{'task_name':'模型停止与异常验收','row_in':3,'row_out':3})
rows=[]
for i in range(3):
 raw=clone('raw_data',env['ids']['ai']['rows'][1],{'item_id':f'AI-SUP-{i}','item_name':f'模型验收品牌 Nova A1 8+256 停止验收{i}'})
 mr=clone('match_results',env['ids']['ai']['rows'][1],{'raw_data_id':raw,'clean_job_id':job})
 for candidate in list(db.execute('SELECT id FROM match_result_candidates WHERE match_result_id=?',(env['ids']['ai']['rows'][0],))):clone('match_result_candidates',candidate[0],{'match_result_id':mr})
 rows.append(mr)
db.commit();db.close();env['ids']['ai_supplement']={'job':job,'rows':rows};(out/'environment.json').write_text(json.dumps(env,ensure_ascii=False,indent=2));print(env['ids']['ai_supplement'])
