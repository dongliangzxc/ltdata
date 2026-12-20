"""Report changes by test, including new tests, using the saved pre-change run."""
from pathlib import Path
from xml.etree import ElementTree
import json
import os

out = Path(os.environ["QA_OUTPUT_DIR"])


def results(name):
    cases = ElementTree.parse(out / f"{name}.xml").findall(".//testcase")
    result = {c.get("classname")+"."+c.get("name"): next((x.tag for x in c if x.tag in {"failure","error","skipped"}), "passed") for c in cases}
    assert len(result)==len(cases)
    return result


before, after = results("baseline"), results("backend")
changes = {k:[before[k],after.get(k)] for k in before if before[k]!=after.get(k)}
new = {k:v for k,v in after.items() if k not in before}
report = dict(before=len(before), after=len(after), passed=list(after.values()).count("passed"), added=new,
              changed=changes, failed=[k for k,v in after.items() if v!="passed"])
(out/"comparison.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(report)
assert not changes and len(new)>=3 and all(v=="passed" for v in new.values())

imports_before, imports_after = results("import-baseline"), results("import")
import_report = dict(total=len(imports_after), passed=list(imports_after.values()).count("passed"),
                     identical=imports_before==imports_after, failed=[k for k,v in imports_after.items() if v!="passed"])
(out/"import-comparison.json").write_text(json.dumps(import_report, ensure_ascii=False, indent=2))
print(import_report)
assert imports_before==imports_after
