"""Compare isolated full pytest runs by test identity, preserving all failures."""
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

out = Path(sys.argv[1])
def read(path):
    cases = {}
    for case in ET.parse(path).iter("testcase"):
        name = case.attrib["classname"] + "::" + case.attrib["name"]
        cases[name] = next((status for status in ("failure", "error", "skipped") if case.find(status) is not None), "passed")
    return cases

before = read(out / "baseline/backend-full.xml")
after = read(out / "backend-full.xml")
failed = {name: status for name, status in after.items() if status in ("error", "failure")}
results = {
    "baseline_junit": Counter(before.values()),
    "candidate_junit": Counter(after.values()),
    "new_failures": [name for name in failed if before.get(name) not in ("error", "failure")],
    "all_failures": list(failed),
    "removed": sorted(before.keys() - after.keys()),
    "added": {name:after[name] for name in sorted(after.keys() - before.keys())},
}
(out / "comparison.json").write_text(json.dumps(results, indent=2, ensure_ascii=False))
print({k:v for k,v in results.items() if k != "all_failures"})
