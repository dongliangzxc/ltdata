"""Persist exact failing-test comparison; never infer baseline status from counts."""
import json
from pathlib import Path
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "outputs/dispatch-export-permissions-20261210"

def failures(name):
    tree = ET.parse(OUT / name)
    failed = {}
    for case in tree.iter("testcase"):
        node = case.find("failure")
        if node is None:
            node = case.find("error")
        if node is not None:
            key = case.attrib["classname"] + "::" + case.attrib["name"]
            failed[key] = {"kind": node.tag, "message": node.attrib.get("message", "")}
    suites = list(tree.iter("testsuite"))
    counts = {k: sum(int(s.attrib.get(k, 0)) for s in suites) for k in ["tests", "failures", "errors", "skipped"]}
    return failed, counts

candidate, candidate_counts = failures("backend-junit.xml")
baseline, baseline_counts = failures("baseline-junit.xml")
result = {"candidateCounts": candidate_counts, "baselineCounts": baseline_counts,
          "candidateOnly": {k: v for k, v in candidate.items() if k not in baseline},
          "baselineOnly": {k: v for k, v in baseline.items() if k not in candidate},
          "sharedFailureCount": len(set(candidate) & set(baseline)),
          "sharedFailures": {k: candidate[k] for k in sorted(set(candidate) & set(baseline))}}
(OUT / "baseline-comparison.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
lines = ["# 全量后端失败逐项对照", "", "候选与基线均使用独立SQLite数据库和临时目录，保留当前工作区原有的无关改动。基线还原本次开始时原为干净状态的后端改动文件，移除本次新增后端文件；测试所需sample_data、frontend、docs、scripts、sql指向同一工作区资源。", ""]
for label, values in [("仅候选失败", result["candidateOnly"]), ("仅基线失败", result["baselineOnly"]), ("两者均失败", result["sharedFailures"])]:
    lines += ["## " + label, "", f"共{len(values)}项。", ""]
    for key, value in values.items():
        message = value["message"].replace("\n", " ")[:260]
        lines += [f"- `{key}`：{value['kind']}；{message}"]
    lines += [""]
(ROOT / "docs/dispatch-export-permissions-acceptance-20261210/全量失败对照.md").write_text("\n".join(lines))
print(json.dumps({k:v for k,v in result.items() if k != "sharedFailures"}, ensure_ascii=False, indent=2))
