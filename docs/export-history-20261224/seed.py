"""Only adjust the disposable fixture before the first login."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile

env = json.loads((Path(os.environ['QA_OUTPUT_DIR']) / 'environment.json').read_text())
runtime = Path(env['runtime']).resolve()
assert runtime.parent == Path(tempfile.gettempdir()).resolve() and runtime.name.startswith('luotu-clean-position-qa-')
ids = env['ids']['jobs']
with sqlite3.connect((runtime / "main.db").as_uri() + "?mode=rw", uri=True) as db:
    assert db.execute("SELECT count(*) FROM users WHERE username LIKE 'audit_%'").fetchone() == (4,)
    db.execute("UPDATE users SET name='李明' WHERE username='audit_admin'")
    db.execute("UPDATE users SET name='王芳' WHERE username='audit_limited'")
    for key, month, week in [('done', 202611, 0), ('transition', 202612, 202701)]:
        job = ids[key]
        db.execute("UPDATE clean_jobs SET week_of_month=?, source_scope=? WHERE id=?",
                   (week, json.dumps(dict(months=[month], platforms=['jd'])), job))
        db.execute("UPDATE cleaned_data SET month=?, week_of_month=? WHERE clean_job_id=?", (month, week, job))
        db.execute("UPDATE raw_data SET month=?, week_of_month=? WHERE id IN (SELECT raw_data_id FROM match_results WHERE clean_job_id=?)", (month, week, job))
        db.execute("UPDATE match_results SET match_status='confirmed' WHERE clean_job_id=? AND match_status='pending'", (job,))
    db.execute("INSERT INTO export_jobs(clean_job_id, filename_prefix, status, error_msg, created_at) VALUES (9999, '未记录', 'error','来源已清理', '2026-12-20 00:00:00')")
    db.execute("""INSERT INTO export_jobs(months, category_code, platforms, filename_prefix, status, filename, token, created_at)
                VALUES ('[202609,202610]', 'tablet', '["jd","tmall"]', '旧范围','done', '已清理.xlsx','missing','2026-12-21 00:00:00')""")
