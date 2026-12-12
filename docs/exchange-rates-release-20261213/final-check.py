"""Recheck saved read-only production evidence; does not access production."""
import json
import os
from pathlib import Path

from openpyxl import load_workbook

root = Path(__file__).resolve().parents[2]
out = Path(os.environ["QA_RELEASE_DIR"])


def read(name):
    return json.loads((out / name).read_text())


before = read("data-before-switch.json")
after = read("data-after-browser.json")
expected_changes = {"revision", "monthly_fx_exists", "monthly_fx_rows", "runtime_hashes"}
unchanged = sorted(set(before) - expected_changes)
for key in unchanged:
    assert before[key] == after[key], key
assert after["revision"] == "p89a1b2c3d4e5"
assert after["monthly_fx_exists"] and after["monthly_fx_rows"] == 0
assert after["runtime_hashes"] == read("runtime-candidate-manifest.json")
assert (out / "worker-before.txt").read_bytes() == (out / "worker-after.txt").read_bytes()
browser = read("production-browser-results.json")
assert len(browser["checks"]) == 6
assert all(c["status"] == "passed" for c in browser["checks"])
for key in ["pageErrors", "serverErrors", "blockedWrites"]:
    assert not browser[key], key
assert read("public-assets.json")["matched"]
assert (out / "production-manual.md").read_bytes() == (root / "docs/使用手册.md").read_bytes()
wb = load_workbook(out / "production-template.xlsx", read_only=True)
assert len(wb.worksheets) == 1
assert list(next(wb.active.values)) == ["平台", "月", "国家/地区", "换成美金汇率", "换成人民币汇率"]
wb.close()
report = {
    "deployed": True,
    "revision": after["revision"],
    "monthly_fx_rows": 0,
    "unchanged_state_checks": unchanged,
    "runtime_modules_matched": len(after["runtime_hashes"]),
    "worker_unchanged": True,
    "production_browser_passed": 6,
    "business_writes_during_browser": 0,
    "public_assets_matched": True,
    "manual_download_exact": True,
    "template_headers_exact": True,
    "scope": "Sampled inventory and selected full-table hashes; not a full database checksum.",
}
(out / "final-verification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
print(json.dumps(report, ensure_ascii=False))
