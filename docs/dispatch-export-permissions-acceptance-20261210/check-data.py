"""Verify persisted authorization, deletion protection and downloaded workbooks."""
import json
import os
from pathlib import Path
import sqlite3
import openpyxl

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get("QA_OUTPUT_DIR", str(ROOT / "outputs/dispatch-export-permissions-20261210")))
env = json.loads((OUT / "environment.json").read_text())
report = json.loads((OUT / "browser-results.json").read_text())
assert len(report["checks"]) == 8 and all(c["status"] == "passed" for c in report["checks"])
assert not report["pageErrors"] and not report["serverErrors"]
runtime = Path(env["runtime"])
monthly = report["checks"][2]["evidence"]
weekly = report["checks"][4]["evidence"]
with sqlite3.connect(runtime / "main.db") as db:
    grants = db.execute("SELECT dispatch_export_categories FROM users WHERE username='grant_reader'").fetchone()[0]
    assert json.loads(grants) == ["headphone"]
    assert db.execute("SELECT COUNT(*) FROM workbench_export_jobs WHERE id=?", (monthly["jid"],)).fetchone()[0] == 0
    assert not (runtime / "exports" / (monthly["job"]["download_url"].split("/")[-1] + "_" + monthly["job"]["filename"])).exists()
    row = db.execute("SELECT status,params,downloaders FROM workbench_export_jobs WHERE id=?", (weekly["jid"],)).fetchone()
    assert row[0] == "done" and json.loads(row[1])["allowed_category_codes"] == ["headphone"]
    assert json.loads(row[2]) == ["grant_reader"]
    assert db.execute("SELECT downloaders FROM workbench_export_jobs WHERE id=?", (env["ids"]["mixed"],)).fetchone()[0] is None
    assert (runtime / "exports" / "qa-mixed_分发结果_mixed.xlsx").exists()
    assert db.execute("SELECT COUNT(*) FROM dispatch_items").fetchone()[0] == 4
for filename, expected in [("monthly.xlsx", "授权验收-month-headphone"), ("weekly.xlsx", "授权验收-week-headphone"), ("batch.xlsx", "授权验收-month-headphone"), ("whitespace.xlsx", "授权验收-month-headphone")]:
    book = openpyxl.load_workbook(OUT / filename)
    values = [str(v) for s in book for r in s.values for v in r]
    assert expected in values and not any("speaker" in value for value in values)
    book.close()
assert (OUT / "downloaded-manual.md").read_bytes() == (ROOT / "docs/使用手册.md").read_bytes()
result = {"browserGroups": 8, "grantsPersisted": True, "authorizedDeletionRemovedRecordAndFile": True,
          "deniedDeletionPreservedRecordAndFile": True, "weeklyDownloaders": ["grant_reader"],
          "dispatchItemsUnchanged": 4, "workbooksContainOnlyAuthorizedCategory": 4, "manualExact": True}
(OUT / "data-check.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
print(json.dumps(result, ensure_ascii=False))
