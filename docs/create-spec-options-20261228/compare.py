"""Compare each existing test with the same test before the feature."""
from collections import Counter
from pathlib import Path
import json
import os
import xml.etree.ElementTree as ET

out = Path(os.environ['QA_OUTPUT_DIR'])


def read(folder, filename="backend-full.xml"):
    cases = ET.parse(out/folder/filename).findall('.//testcase')
    data = {}
    for case in cases:
        key = case.get('classname')+'.'+case.get('name')
        issue = next((item for item in case if item.tag in ['failure', 'error', 'skipped']), None)
        data[key] = ('passed','') if issue is None else (issue.tag, issue.get('message','')[:320])
    assert len(cases) == len(data)
    return data


before, after = read('baseline'), read('candidate')
added = sorted(after.keys()-before.keys())
changed = {key:[before[key],after.get(key)] for key in before
           if key not in after or before[key][0]!=after[key][0]}
messages = {key:[before[key][1],after[key][1]] for key in after.keys() & before.keys()
            if before[key][1] != after[key][1]}
failures = {key:info for key,info in after.items() if info[0] != 'passed'}
summary = {name:dict(Counter(x[0] for x in data.values())) for name,data in [('baseline',before),('candidate',after)]}
print(summary, 'added',len(added),'changes',len(changed),'message differences',len(messages))
report = dict(summary=summary,added=added,changed=changed,
              message_differences=messages,failures=failures)
if all((out/name/'recheck.xml').exists() for name in ['baseline','candidate']):
    checks = {name:read(name, 'recheck.xml') for name in ['baseline','candidate']}
    report['rechecked'] = checks
    assert checks['baseline'].keys() == checks['candidate'].keys()
    for name, data in [('baseline', before), ('candidate', after)]:
        data.update(checks[name])
    report['remaining_changes'] = {key:[before[key],after.get(key)] for key in before
                                   if key not in after or before[key][0]!=after[key][0]}
    report['remaining_failures'] = [key for key,value in after.items() if value[0] in ['error','failure']]
    print('After targeted repeats', len(report['remaining_failures']), 'failures/errors, changes',report['remaining_changes'])
(out/'comparison.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
assert all(after[key][0] == 'passed' for key in [*changed, *added])
