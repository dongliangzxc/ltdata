"""Check isolated suite outcomes, source/download parity and Playwright evidence."""
import json
import os
from pathlib import Path
import re
from xml.etree import ElementTree
from zipfile import ZipFile

root = Path(__file__).resolve().parents[2]
out = Path(os.environ["QA_OUTPUT_DIR"])
baseline = Path(os.environ.get("QA_BASELINE", root/"outputs/review-fields-20261220/baseline"))


def outcomes(folder):
    cases = ElementTree.parse(folder/"backend-tests.xml").findall(".//testcase")
    return {c.get("classname")+"::"+c.get("name"):
            next((k for k in ("error", "failure", "skipped") if c.find(k) is not None), "passed")
            for c in cases}


before = outcomes(baseline)
current = outcomes(out)
legacy = outcomes(out/"legacy")
comparison = {
    "baseline": len(before), "current": len(current), "legacy": len(legacy),
    "added": {k:v for k,v in current.items() if k not in before},
    "removed": sorted(before.keys()-current.keys()),
    "changed": {k:[before[k], v] for k,v in current.items() if k in before and v != before[k]},
    "failures": [k for k,v in (current | legacy).items() if v != "passed"],
}
(out/"backend-comparison.json").write_text(json.dumps(comparison, indent=2, ensure_ascii=False))
assert not comparison["removed"] and not comparison["changed"]
assert not current.keys() & legacy.keys()
assert all(v == "passed" for v in [*legacy.values(), *comparison["added"].values()])
assert "FAILED=[]" in (out/"frontend-tests.log").read_text()
print(len(current)+len(legacy), "backend tests,", len(comparison["failures"]), "baseline failures")
asset = re.search(r"/assets/index-[\w-]+\.js", (out/"dist/index.html").read_text()).group()
for suite, total in [("browser",11), ("related",9), ("batch",1), ("position",18)]:
    folder = out/suite
    results = json.loads((folder/"browser-results.json").read_text())
    assert len(results["checks"]) == total
    assert all(c.get("status","passed") == "passed" for c in results["checks"])
    assert not any(results.get(k) for k in ["failure","pageErrors","serverErrors","errors"])
    if suite != "batch":
        assert (folder/"downloaded-manual.md").read_bytes() == (root/"docs/使用手册.md").read_bytes()
    data = json.loads((folder/("data-check.json" if suite=="position" else "data-results.json")).read_text())
    assert data
    log = (folder/"server.log").read_text()
    assert asset in log and "Traceback (most recent call last)" not in log and not re.search(r'HTTP/1.1" 5\d\d',log)
    traces = list(folder.glob("*.zip"))
    assert traces
    for trace in traces:
        with ZipFile(trace) as z:
            assert z.testzip() is None
    print(suite, total, "browser scenarios,", len(traces), "readable traces,", asset)
