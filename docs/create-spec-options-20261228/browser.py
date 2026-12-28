"""Re-run creation suggestion checks using the isolated model review fixture and built assets."""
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
out = Path(os.environ.get("QA_OUTPUT_DIR", root/"outputs/create-spec-options-20261228")).resolve()
port = int(os.environ.get("QA_PORT", "8247"))
env = dict(os.environ, QA_OUTPUT_DIR=str(out), QA_PORT=str(port), QA_DIST=str(out/"dist"),
           QA_BACKEND_ROOT=str(root/"backend"))
assert (out/"dist/index.html").is_file()
if "--verify" not in sys.argv:
    with socket.socket() as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1",port))


def state(db):
    return db.execute("SELECT id,model_id,match_status FROM match_results ORDER BY id").fetchall()


def verify(db, xr, before, count):
    rows = db.execute("""SELECT model_code, spec_name, spec_value FROM models m
        LEFT JOIN model_specs s ON s.model_id=m.id WHERE model_code LIKE 'QA-%'
        ORDER BY model_code,spec_name""").fetchall()
    assert rows == [('QA-ONLY', None, None), ('QA-TAB', '处理器', '验收芯片'),
                    ('QA-TAB', '屏幕尺寸', '11'), ('QA-TAB', '屏幕类型', 'OLED'),
                    ('QA-XR', '产品类型', '轻量眼镜')], rows
    assert db.execute("SELECT count(*) FROM models").fetchone()[0] == count+3
    model = db.execute("SELECT id FROM models WHERE model_code='QA-XR'").fetchone()[0]
    after = state(db)
    assert after == [(i,model,'confirmed') if i == xr else (i,m,s) for i,m,s in before]
    assert db.execute("SELECT spec_values FROM metadata_specs WHERE spec_name='屏幕类型'").fetchone()[0] == 'LCD,OLED'
    manual = out/'built-manual.md'
    assert (out/'spec-manual.md').read_bytes() == (manual if manual.exists() else root/'docs/使用手册.md').read_bytes()
    (out/'spec-sql.json').write_text(json.dumps(dict(specs=rows, before=before,
        after=after, manualExact=True),ensure_ascii=False,indent=2))


if '--verify' in sys.argv:
    info = json.loads((out/'environment.json').read_text())
    runtime = Path(info['runtime'])
    assert runtime.name.startswith('luotu-model-review-')
    initial = json.loads((out/'data-before.json').read_text())
    ids = info['ids']
    xr = ids['xr']['rows'][0]['id']
    busy = ids['busy']['rows'][0]['id']
    before = [(r['id'], r['model_id'], r['match_status']) for r in initial['matches']]
    before = [(i, ids['models']['vrar_full'], 'matched') if i == xr else
              (i, 999999, 'confirmed') if i == busy else (i,m,s) for i,m,s in before]
    with sqlite3.connect(f"file:{runtime/'main.db'}?mode=ro", uri=True) as db:
        verify(db,xr,before,initial['counts']['models'])
        assert db.execute('SELECT COUNT(*) FROM model_specs').fetchone()[0] == initial['counts']['model_specs']+4
    print("SQL and manual verified against the initial isolated database and built documentation")
    sys.exit(0)

with (out/'spec-server.log').open('w') as log:
    server = subprocess.Popen([sys.executable,root/'docs/create-model-layout-acceptance-20261214/server.py'],
                              cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(900):
            if server.poll() is not None:
                raise RuntimeError("See spec-server.log")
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
                with (out/'spec-browser.log').open('w') as log:
                    subprocess.run([env.get('QA_NODE','node'),here/'browser.cjs'],cwd=root,env=env,
                                   stdout=log,stderr=subprocess.STDOUT,check=True)
                verify(db,xr,before,count)
                print('Creation browser, API, SQL and manual passed')
    finally:
        server.terminate()
        server.wait(timeout=60)
