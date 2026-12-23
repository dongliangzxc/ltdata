"""Run a built UI against the existing isolated model fixture plus category-specific brands."""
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
fixture = root / "docs/create-model-layout-acceptance-20261214"
out = Path(os.environ.get("QA_OUTPUT_DIR", root / "outputs/brand-link-20261223")).resolve()
port = int(os.environ.get("QA_PORT", "8275"))
env = dict(os.environ, QA_PORT=str(port), QA_OUTPUT_DIR=str(out), QA_DIST=str(out.parent / "dist"),
           QA_BACKEND_ROOT=str(root / "backend"))
out.mkdir(exist_ok=True,parents=True)
assert (out.parent / "dist/index.html").is_file()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", port))


def seed(db, ids):
    db.executescript("""
        INSERT INTO categories(code,name,sort_order,created_at) VALUES ('laptop','笔记本',10,CURRENT_TIMESTAMP);
        INSERT INTO brands(brand_code,brand_name,status,brand_alias_name) VALUES ('TLXT','原有名称','active','旧写法');
        INSERT INTO brand_categories(brand_code,category_code) VALUES ('TLXT','projector');
        INSERT INTO brand_aliases(brand_code,alias_name,is_active) VALUES ('TLXT','旧写法',1);
        UPDATE raw_data SET brand_raw='TLXT' WHERE item_id='AUDIT-xr-0';
    """)
    db.execute("UPDATE match_results SET match_status='matched',model_id=? WHERE id=?",
               (ids["models"]["vrar_full"], ids["xr"]["rows"][0]["id"]))
    db.commit()


def snapshot(db):
    return db.execute("SELECT id,model_id,match_status FROM match_results ORDER BY id").fetchall()


def verify(db, ids, before):
    assert snapshot(db) == before
    rows = db.execute("SELECT model_code,brand_code,brand_name,category_code FROM models WHERE brand_code='TLXT'").fetchall()
    assert rows == [('QA-LINK','TLXT','原有名称','laptop')], rows
    categories = db.execute("SELECT category_code FROM brand_categories WHERE brand_code='TLXT' ORDER BY 1").fetchall()
    assert categories == [('headphone',), ('laptop',), ('projector',), ('vrar',)], categories
    assert db.execute("SELECT brand_name,brand_alias_name FROM brands WHERE brand_code='TLXT'").fetchall() == [('原有名称','旧写法')]
    assert db.execute("SELECT alias_name FROM brand_aliases WHERE brand_code='TLXT'").fetchall() == [('旧写法',)]
    assert not db.execute("SELECT 1 FROM brands WHERE brand_code='CONFLICT'").fetchall()
    assert (out/'manual.md').read_bytes() == (root/'docs/使用手册.md').read_bytes()
    (out/'sql.json').write_text(json.dumps(dict(models=rows, categories=categories, originalPreserved=True,
        unchanged=len(before),manualExact=True), ensure_ascii=False, indent=2))


with (out/"server.log").open("w") as log:
    server = subprocess.Popen([sys.executable, fixture/"server.py"], cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(360):
            if server.poll() is not None:
                raise RuntimeError("See server.log")
            try:
                if urlopen(f"http://127.0.0.1:{port}/health", timeout=1).status == 200:
                    break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError("Server timeout")
        info = json.loads((out/"environment.json").read_text())
        runtime = Path(info["runtime"])
        assert runtime.name.startswith("luotu-model-review-") and info["url"] == f"http://127.0.0.1:{port}"
        with sqlite3.connect(runtime/"main.db") as db:
            seed(db, info["ids"])
            before = snapshot(db)
            if "--preview" in sys.argv:
                print(info["url"], flush=True)
                server.wait()
            else:
                with (out/"browser.log").open("w") as output:
                    subprocess.run([env.get("QA_NODE","node"), here/"browser.cjs"], env=env, cwd=root,
                                   stdout=output, stderr=subprocess.STDOUT, check=True)
                verify(db, info["ids"], before)
                print("Browser and SQL passed")
    finally:
        server.terminate()
        server.wait(timeout=15)
