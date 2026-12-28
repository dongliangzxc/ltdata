"""Exercise the built app in an independent temporary model-review database."""
import json
import os
import socket
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

here = Path(__file__).resolve().parent
root = Path(os.getenv("QA_SOURCE_ROOT", here.parents[1])).resolve()
out = Path(os.environ["QA_OUTPUT_DIR"]).resolve()
port = int(os.getenv("QA_PORT", "8298"))
env = dict(os.environ, QA_PORT=str(port), QA_DIST=str(out/"dist"), QA_BACKEND_ROOT=str(root/"backend"))
assert (out/"dist/index.html").is_file()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", port))

names = "产品类型 是否带屏 AI功能 NFC功能 产品系列 价格段 传感器 功能 大模型 定位功能 定位技术 屏幕尺寸 屏幕类型 微信功能 续航时间 蓝牙版本 防水等级 兼容系统 外壳材质".split()
names.append("LongAttributeNameWithoutSpaces" * 2)


def state(db):
    return db.execute("SELECT id,model_id,match_status FROM match_results ORDER BY id").fetchall()


def exercise(db, ids):
    db.executemany("""INSERT INTO metadata_specs
        (category_code,spec_name,spec_type,required,single_select,sort_order,created_at,updated_at)
        VALUES ('vrar',?,'文本型',0,1,?,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""",
        [(name, i) for i, name in enumerate(names[1:], 1)])
    db.commit()
    before = state(db)
    originals = db.execute("SELECT * FROM models ORDER BY id").fetchall()
    specs = db.execute("SELECT * FROM model_specs ORDER BY id").fetchall()
    if "--preview" in sys.argv:
        print(f"http://127.0.0.1:{port}/match?job_id={ids['xr']['job']}", flush=True)
        server.wait()
        return
    (out/"fields.json").write_text(json.dumps(names, ensure_ascii=False))
    with (out/"grid-browser.log").open("w") as log:
        subprocess.run([env.get("QA_NODE", "node"), here/"browser.cjs"], cwd=root, env=env,
                       stdout=log, stderr=subprocess.STDOUT, check=True)
    new = db.execute("SELECT id,brand_code,category_code FROM models WHERE model_code='GRID-XR'").fetchall()
    assert len(new) == 1 and new[0][1:] == ("AUDIT","vrar"), new
    mid = new[0][0]
    actual = db.execute("SELECT spec_name,spec_value FROM model_specs WHERE model_id=? ORDER BY id", (mid,)).fetchall()
    assert actual == [(names[0], "眼镜"), (names[5], "中档"), (names[-1], "末项")], actual
    assert db.execute("SELECT * FROM models WHERE id<>? ORDER BY id",(mid,)).fetchall() == originals
    assert db.execute("SELECT * FROM model_specs WHERE model_id<>? ORDER BY id",(mid,)).fetchall() == specs
    assert before == state(db)
    assert (out/"grid-manual.md").read_bytes() == (root/"docs/使用手册.md").read_bytes()
    (out/"grid-sql.json").write_text(json.dumps(dict(created=new, specs=actual,
        unchangedModels=len(originals), unchangedSpecs=len(specs), unchangedMatches=len(before),
        manualExact=True), ensure_ascii=False, indent=2))


with (out/"grid-server.log").open("w") as log:
    server = subprocess.Popen([sys.executable, root/"docs/create-model-layout-acceptance-20261214/server.py"],
                              env=env, cwd=root, stdout=log, stderr=subprocess.STDOUT)
    try:
        url = f"http://127.0.0.1:{port}"
        for _ in range(480):
            if server.poll() is not None:
                raise RuntimeError("See grid-server.log")
            try:
                if urlopen(url+"/health", timeout=2).status == 200:
                    break
            except OSError:
                time.sleep(.25)
        else:
            raise RuntimeError("Server timeout")
        info = json.loads((out/"environment.json").read_text())
        runtime = Path(info["runtime"])
        assert runtime.name.startswith("luotu-model-review-") and info["url"] == url
        with sqlite3.connect(runtime/"main.db") as db:
            exercise(db, info["ids"])
    finally:
        server.terminate()
        server.wait(timeout=60)
