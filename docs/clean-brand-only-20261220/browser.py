"""Use the shared disposable FastAPI fixture and verify persisted state separately."""
from openpyxl import load_workbook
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
out = Path(os.environ.get("QA_OUTPUT_DIR", root/"outputs/clean-brand-only-20261220")).resolve()
port = int(os.environ.get("QA_PORT", "8197"))
env = dict(os.environ, QA_OUTPUT_DIR=str(out), QA_PORT=str(port), QA_DIST=str(out/"dist"),
           QA_BACKEND_ROOT=str(root/"backend"))
assert (out/"dist/index.html").is_file()
with socket.socket() as sock:
    sock.bind(("127.0.0.1", port))


def rows(db):
    return db.execute("SELECT id, model_id, match_status FROM match_results ORDER BY id").fetchall()


def verify(db, ids, before, last_id):
    models = db.execute("""SELECT id,category_code,brand_code,series,model_code,model_name FROM models
                           WHERE id>? ORDER BY id""", (last_id,)).fetchall()
    assert [r[1:] for r in models] == [
        ("tablet","AUDIT",None,None,None),
        ("tablet","AUDIT","测试系列","PART",None),
        ("tablet","AUDIT",None,None,None),
        ("headphone","AUDIT",None,None,None),
        ("vrar","AUDIT",None,"XR-FULL",None),
        ("tablet","QA_NEW","管理系列","CATALOG",None),
        ("regression_category","AUDIT",None,None,None),
        ("camera","AUDIT",None,None,None),
        ("headphone","AUDIT",None,None,None),
    ], models
    specs = db.execute("""SELECT m.model_code,s.spec_name,s.spec_value FROM models m JOIN model_specs s
                          ON s.model_id=m.id WHERE m.id>? AND m.id<>? ORDER BY m.id, s.spec_name""", (last_id, models[0][0])).fetchall()
    assert set(specs) == {("PART","屏幕尺寸","11"), ("XR-FULL","产品类型","眼镜"),
                          ("CATALOG","屏幕尺寸","9"), ("CATALOG","处理器","芯片")} and len(specs)==4, specs
    completed = dict(db.execute("SELECT spec_name,spec_value FROM model_specs WHERE model_id=?", (models[0][0],)))
    assert completed["处理器"]=="验收芯片" and completed["屏幕尺寸"]=="10", completed
    book = load_workbook(out/"review.xlsx", read_only=True, data_only=True)
    summary = list(book["机型汇总"].values)
    assert len(summary)==2 and summary[1][:5]==(models[0][0],"AUDIT",None,None,1), summary
    assert set(summary[1][-1].split("、")) == {"屏幕尺寸","处理器"}
    items = list(book["机型核对明细"].values)
    assert len(items)==2 and items[1][0]==ids["main"]["rows"][0]["id"], items
    book.close()
    changes = {i:(m,s) for i,m,s in rows(db) if (i,m,s) not in before}
    assert changes == {ids["main"]["rows"][0]["id"]:(models[0][0],"confirmed"),
                       ids["headphone"]["rows"][2]["id"]:(models[3][0],"model_pending"),
                       ids["xr"]["rows"][0]["id"]:(models[4][0],"confirmed")}, changes
    assert db.execute("SELECT category_code FROM brand_categories WHERE brand_code='QA_NEW'").fetchall() == [('tablet',)]
    assert (out/"manual.md").read_bytes() == (root/"docs/使用手册.md").read_bytes()
    (out/"sql.json").write_text(json.dumps(dict(models=models, specs=specs, changes=changes, before=before,
        after=rows(db), completed=completed, review=summary, manualExact=True), ensure_ascii=False, indent=2))


with (out/"server.log").open("w") as log:
    server = subprocess.Popen([sys.executable,root/"docs/create-model-layout-acceptance-20261214/server.py"],
                              cwd=root,env=env,stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(900):
            if server.poll() is not None:
                raise RuntimeError("See server.log")
            try:
                if urlopen(f"http://127.0.0.1:{port}/health", timeout=4).status == 200:
                    break
            except OSError:
                time.sleep(.4)
        else:
            raise RuntimeError("Server timeout")
        info = json.loads((out/"environment.json").read_text())
        runtime = Path(info["runtime"])
        assert runtime.name.startswith("luotu-model-review-") and info["url"] == f"http://127.0.0.1:{port}"
        ids = info["ids"]
        with sqlite3.connect(runtime/"main.db") as db:
            # Adapt the fixture's spare projector job to the screenshot scenario in this disposable DB.
            db.execute("INSERT INTO categories(code,name,created_at) VALUES('camera','监控摄像头',CURRENT_TIMESTAMP)")
            db.execute("""INSERT INTO category_extra_fields(category_code,field_key,field_label,field_type,
                       required,sort_order,created_at,updated_at)
                       VALUES('camera','series','产品系列','text',1,0,CURRENT_TIMESTAMP,CURRENT_TIMESTAMP)""")
            db.execute("UPDATE clean_jobs SET category_code='camera',dispatch_category_code='camera' WHERE id=?",
                       (ids['projector']['job'],))
            db.execute("UPDATE clean_job_items SET category_code='camera' WHERE clean_job_id=?", (ids['projector']['job'],))
            db.execute("UPDATE models SET category_code='camera' WHERE category_code='projector'")
            db.execute("UPDATE match_results SET model_id=999999, match_status='confirmed' WHERE id=?",
                       (ids["busy"]["rows"][0]["id"],))
            db.commit()
            before = rows(db)
            last_id = db.execute("SELECT MAX(id) FROM models").fetchone()[0]
            if "--preview" in sys.argv:
                print(info["url"]+"/match?job_id="+str(ids["main"]["job"]), flush=True)
                server.wait()
            else:
                with (out/"browser.log").open("w") as output:
                    subprocess.run([env.get("QA_NODE","node"),here/"browser.cjs"], cwd=root, env=env,
                                   stdout=output,stderr=subprocess.STDOUT,check=True)
                verify(db, ids, before, last_id)
                print("Browser, SQL and manual passed")
    finally:
        server.terminate()
        server.wait(timeout=60)
