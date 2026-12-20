"""Compare all associated pytest outcomes by node, without relying on summary totals."""
from pathlib import Path
from xml.etree import ElementTree
import json
import os

out = Path(os.environ.get('QA_OUTPUT_DIR', Path(__file__).resolve().parents[2]/'outputs/model-brand-category-20261220'))


def read(name):
    cases = ElementTree.parse(out / f'{name}.xml').findall('.//testcase')
    result = {row.get('classname')+'.'+row.get('name'): next((child.tag for child in row if child.tag in ('failure','error','skipped')), 'passed') for row in cases}
    assert len(result) == len(cases)
    return result


before, after = read('baseline'), read('backend')
changes = {case: [before.get(case), after.get(case)] for case in sorted(set(before) | set(after)) if before.get(case) != after.get(case)}
result = dict(tests=len(after), changes=changes, failures=[name for name,status in after.items() if status!='passed'])
(out / 'comparison.json').write_text(json.dumps(result, indent=2))
print(result)
assert not changes
