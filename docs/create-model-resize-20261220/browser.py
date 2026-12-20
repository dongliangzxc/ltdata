"""Re-run resize checks using the isolated model review fixture and built assets."""
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import time
from urllib.request import urlopen

here = Path(__file__).resolve().parent
root = here.parents[1]
out = Path(os.environ.get("QA_OUTPUT_DIR", root/"outputs/create-model-resize-20261220")).resolve()
port = int(os.environ.get("QA_PORT", "8193"))
env = dict(os.environ, QA_OUTPUT_DIR=str(out), QA_PORT=str(port), QA_DIST=str(out/"dist"),
           QA_BACKEND_ROOT=str(root/"backend"))
assert (out/"dist/index.html").is_file()
with socket.socket() as sock:
    sock.bind(("127.0.0.1",port))


def state(db):
    return db.execute("SELECT id,model_id,match_status FROM match_results ORDER BY id").fetchall()


def verify(db, xr, before, count):
    rows = db.execute("SELECT id,brand_code,category_code FROM models WHERE model_code='RESIZE-XR'").fetchall()
    assert len(rows) == 1 and rows[0][1:] == ('AUDIT','vrar'), rows
    assert db.execute("SELECT count(*) FROM models").fetchone()[0] == count+1
    model = rows[0][0]
    specs = db.execute("SELECT spec_name,spec_value FROM model_specs WHERE model_id=?", (model,)).fetchall()
    assert specs == [('产品类型','眼镜')], specs
    after = state(db)
    assert after == [(i,model,'confirmed') if i == xr else (i,m,s) for i,m,s in before]
    assert (out/'resize-manual.md').read_bytes() == (root/'docs/使用手册.md').read_bytes()
    (out/'resize-sql.json').write_text(json.dumps(dict(models=rows, specs=specs, before=before,
        after=after, manualExact=True),ensure_ascii=False,indent=2))


with (out/'resize-server.log').open('w') as log:
    server = subprocess.Popen([sys.executable,root/'docs/create-model-layout-acceptance-20261214/server.py'],
                              cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(900):
            if server.poll() is not None:
                raise RuntimeError("See resize-server.log")
            try:
                if urlopen(f"http://127.0.0.1:{port}/health",timeout=5).status == 200:
                    break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError("Server timeout")
        info = json.loads((out/"environment.json").read_text())
        runtime = Path(info['runtime'])
        assert runtime.name.startswith('luotu-model-review-') and info['url'] == f"http://127.0.0.1:{port}"
        ids = info['ids']
        xr = ids['xr']['rows'][0]['id']
        with sqlite3.connect(runtime/'main.db') as db:
            db.execute("UPDATE match_results SET model_id=?,match_status='matched' WHERE id=?",
                       (ids['models']['vrar_full'],xr))
            db.execute("UPDATE match_results SET model_id=999999,match_status='confirmed' WHERE id=?",
                       (ids['busy']['rows'][0]['id'],))
            db.commit()
            before = state(db)
            count = db.execute("SELECT count(*) FROM models").fetchone()[0]
            if '--preview' in sys.argv:
                print(info['url']+'/match?job_id='+str(ids['xr']['job']),flush=True)
                server.wait()
            else:
                with (out/'resize-browser.log').open('w') as log:
                    subprocess.run([env.get('QA_NODE','node'),here/'browser.cjs'],cwd=root,env=env,
                                   stdout=log,stderr=subprocess.STDOUT,check=True)
                verify(db,xr,before,count)
                print('Resize browser, API, SQL and manual passed')
    finally:
        server.terminate()
        server.wait(timeout=60)
