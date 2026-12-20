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
out = Path(os.environ.get("QA_OUTPUT_DIR", root / "outputs/model-brand-category-20261220")).resolve()
port = int(os.environ.get("QA_PORT", "8169"))
env = dict(os.environ, QA_PORT=str(port), QA_OUTPUT_DIR=str(out), QA_DIST=str(out / "dist"),
           QA_BACKEND_ROOT=str(root / "backend"))
assert (out / "dist/index.html").is_file()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", port))


def seed(db, ids):
    def insert(code, name, category):
        db.execute("INSERT INTO brands(brand_code,brand_name,status) VALUES(?,?,'active')", (code, name))
        if category:
            db.execute("INSERT INTO brand_categories(brand_code,category_code) VALUES(?,?)", (code, category))

    insert("XR_PH", "飞利浦", "vrar")
    insert("TAB_PH", "飞利浦", "tablet")
    insert("FREE", "飞利浦", None)
    insert("NO_NAME", None, "vrar")
    insert("AUDIO", "音频专用", "headphone")
    insert("HISTORY", "存量眼镜", None)
    db.execute("INSERT INTO models(brand_code,category_code,model_code,status) VALUES('HISTORY','vrar','XR-OLD','active')")
    for i in range(2001):
        insert(f"PAGE{i:04}", f"跨页品牌{i:04}", "empty")
    db.execute("UPDATE match_results SET model_id=999999,match_status='confirmed' WHERE id=?",
               (ids["busy"]["rows"][0]["id"],))
    db.execute("UPDATE match_results SET match_status='matched',model_id=? WHERE id=?",
               (ids["models"]["vrar_full"], ids["xr"]["rows"][0]["id"]))
    db.commit()


def snapshot(db):
    return db.execute("SELECT id,model_id,match_status FROM match_results ORDER BY id").fetchall()


def verify(db, ids, before):
    rows = db.execute("SELECT model_code,brand_code,brand_name,category_code FROM models WHERE model_code LIKE 'QA-%' ORDER BY model_code").fetchall()
    assert rows == [
        ("QA-BATCH", "TAB_PH", "飞利浦", "tablet"),
        ("QA-DEFER", "AUDIO", "音频专用", "headphone"),
        ("QA-INLINE", "INLINE", "新增品牌", "tablet"),
        ("QA-LAST", "PAGE2000", "跨页品牌2000", "empty"),
        ("QA-SINGLE", "HISTORY", "存量眼镜", "vrar"),
    ], rows
    assert db.execute("SELECT category_code FROM brand_categories WHERE brand_code='INLINE'").fetchall() == [('tablet',)]
    assert not db.execute("SELECT 1 FROM models WHERE model_code IN ('FORBIDDEN','DENIED')").fetchall()
    assert not db.execute("SELECT 1 FROM brand_categories WHERE brand_code='FREE'").fetchall()
    changed = [row for row in snapshot(db) if row not in before]
    actual = {i: (db.execute("SELECT model_code FROM models WHERE id=?", (mid,)).fetchone()[0], status)
              for i, mid, status in changed}
    assert actual == {ids['xr']['rows'][0]['id']: ('QA-SINGLE', 'confirmed'),
                      ids['headphone']['rows'][2]['id']: ('QA-DEFER', 'model_pending')}, actual
    specs = db.execute("SELECT m.model_code,s.spec_name,s.spec_value FROM models m JOIN model_specs s ON s.model_id=m.id WHERE m.model_code LIKE 'QA-%' ORDER BY 1,2").fetchall()
    assert set(specs) == {('QA-SINGLE','产品类型','眼镜'), ('QA-INLINE','处理器','芯片'), ('QA-INLINE','屏幕尺寸','11')}, specs
    assert (out/'manual.md').read_bytes() == (root/'docs/使用手册.md').read_bytes()
    (out/'sql.json').write_text(json.dumps(dict(models=rows, specs=specs, changed=actual, manualExact=True,
        unchanged=len(before)-len(changed)), ensure_ascii=False, indent=2))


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
