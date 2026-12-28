"""Create monthly and weekly examples only in the new disposable fixture."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile

folder = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((folder / 'environment.json').read_text())
runtime = Path(env['runtime']).resolve()
assert runtime.parent == Path(tempfile.gettempdir()).resolve() and runtime.name.startswith('luotu-clean-position-qa-')
ids = env['ids']['jobs']
with sqlite3.connect((runtime / 'main.db').as_uri() + '?mode=rw', uri=True) as db:
    assert db.execute("SELECT count(*) FROM users WHERE username LIKE 'audit_%'").fetchone() == (4,)
    partial = db.execute("""INSERT INTO models(brand_code, brand_name, model_code, model_name, category_code, series, status)
                          VALUES ('AUDIT', '验收品牌', 'PART', '待补型号', 'camera', '待补系列', 'active')""").lastrowid
    db.execute("UPDATE match_results SET model_id=? WHERE match_status='attrs_pending'", (partial,))
    for key, month, week in [('attrs', 202611, 0), ('model', 202610, 0), ('url', 202611, 202646)]:
        job = ids[key]
        db.execute("UPDATE clean_jobs SET week_of_month=?, source_scope=?, task_name=? WHERE id=?",
                   (week, json.dumps(dict(months=[month], platforms=['jd'])), f'监控摄像头 / jd / {month} {key}', job))
        db.execute("UPDATE cleaned_data SET month=?, week_of_month=? WHERE clean_job_id=?", (month, week, job))
        db.execute("UPDATE raw_data SET month=?, week_of_month=? WHERE id IN (SELECT raw_data_id FROM match_results WHERE clean_job_id=?)", (month, week, job))
        if key != 'attrs':
            db.execute("UPDATE match_results SET match_status='attrs_pending',model_id=? WHERE clean_job_id=?", (partial, job))
    db.execute("UPDATE match_results SET match_status='attrs_pending',model_id=? WHERE id=?",
               (partial, env['ids']['rows']['pending1']))
    (folder / 'fixture.json').write_text(json.dumps({'partial_model': partial}))
