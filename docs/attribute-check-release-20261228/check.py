"""Verify named test outcomes, built frontend, API checks and browser evidence before release."""
import hashlib, json, os, re, subprocess, zipfile
from pathlib import Path
import xml.etree.ElementTree as ET
from collections import Counter
out=Path(os.environ["O"])
def load(path):return json.loads((out/path).read_text())
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def cases(path):
    results={}
    for case in ET.parse(out/path).iter('testcase'):
        key=case.get("classname")+"::"+case.get("name")
        assert key not in results
        err=next((x for x in case if x.tag in {"failure","error","skipped"}),None)
        results[key]=["passed",""] if err is None else [err.tag,err.get("message","").split("\n")[0]]
    return results
base,final=cases("base.xml"),cases("final/full.xml")
bad={"failure","error"}
new_errors={k:v for k,v in final.items() if v[0] in bad and base.get(k)!=v}
removed=sorted(base.keys()-final.keys())
added={k:v[0] for k,v in final.items() if k not in base}
report={"baseline":Counter(v[0] for v in base.values()),"candidate":Counter(v[0] for v in final.values()),
        "changed_failures":new_errors,"removed_or_renamed":removed,"added_or_renamed":added,
        "resolved":sorted(k for k in base if base[k][0] in bad and final.get(k,[""])[0]=="passed"),
        "remaining":{k:v for k,v in final.items() if v[0] in bad}}
(out/"comparison.json").write_text(json.dumps(report,indent=2,ensure_ascii=False))
print(report["baseline"],report["candidate"],"new or changed",list(new_errors))
assert not new_errors and all(x=="passed" for x in added.values())
assert all(base[k][0]=="passed" for k in removed)
assert not [k for k,v in final.items() if v[0]=="skipped" and v!=base.get(k)]
assert sum(k.startswith("tests.test_attribute_checks::") and v[0]=="passed" for k,v in final.items())>=27
assert not any(v[0] in bad for v in cases("focused.xml").values())
assert not subprocess.check_output(["git","diff","--name-only"])
assert (out/"verified-result").read_text().strip()=="0"
assert "built in" in (out/"build.log").read_text()
assert (out/"final/frontend-tests.log").read_text().strip().endswith("FILES=%d FAILED=[]"%len(list(Path("frontend/src").rglob("*.test.cjs"))))
for p,digest in load("tested.json").items():
    assert sha(Path(p))==digest,p
dist=out/"dist"
assert {str(f.relative_to(dist)):sha(f) for f in dist.rglob("*") if f.is_file()}==load("build-digests.json")
subprocess.run(["node","frontend/scripts/sync-manual.mjs","--check"],check=True)
result=load("browser/browser-results.json")
assert not result.get("errors") and not result.get("failure") and len(result["checks"])==7
assert sha(Path("docs/使用手册.md"))==sha(out/"browser/downloaded-manual.md")
assert "PASS DB isolation" in (out/"browser/data.log").read_text()
for role in ["admin","limited","denied"]:
    with zipfile.ZipFile(out/("browser/lock_"+role+".zip")) as z:assert z.testzip() is None
print("Candidate, tests, build, browser and manual verified")
