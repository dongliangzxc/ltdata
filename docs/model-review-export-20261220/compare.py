import json
import os
from pathlib import Path
from xml.etree import ElementTree

out = Path(os.environ.get("QA_OUTPUT_DIR", Path(__file__).resolve().parents[2]/"outputs/model-review-export-20261220"))


def collect(folder):
    cases = ElementTree.parse(folder/"backend-tests.xml").iter("testcase")
    return {f"{case.get('classname')}.{case.get('name')}":
            next((tag for tag in ('failure', 'error', 'skipped') if case.find(tag) is not None), 'pass')
            for case in cases}


before, after = collect(out/'baseline'), collect(out)
report = {'baseline':len(before), 'current':len(after),
          'failed': [k for k,v in after.items() if v in ('failure','error')],
          'passed': sum(v=='pass' for v in after.values()),
          'changes':{k:[before.get(k),after.get(k)] for k in sorted(before.keys()|after.keys())
                     if before.get(k)!=after.get(k)}}
(out/'comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(report)
