"""Match full-suite results by test name, preserving original evidence."""
from collections import Counter
from pathlib import Path
import json
import xml.etree.ElementTree as ET

here = Path(__file__).resolve().parent
out = here.parents[1] / "outputs/export-history-20261224"


def read(path):
    cases = {}
    for t in ET.parse(path).iter('testcase'):
        key = t.get('classname') + '::' + t.get('name')
        status = next((field for field in ('failure', 'error', 'skipped') if t.find(field) is not None), 'passed')
        element = t.find(status)
        cases[key] = (status, element.get('message', '')[:160] if element is not None else '')
    return cases


before = read(out / 'baseline/backend-full.xml')
after = read(out / 'backend-full.xml')
targeted = read(out / 'compatible/backend-full.xml')
bad = {'failure', 'error'}
new_failures = [k for k in after if after[k][0] in bad and before.get(k, ('',))[0] not in bad]
missing = sorted(before.keys() - after.keys())
summary = {
    'new_failures':new_failures, 'missing_tests':missing,
    'new_tests':sorted(after.keys()-before.keys()),
    'changes': {k:[before[k][0],after[k][0]] for k in before.keys() & after.keys() if before[k][0]!=after[k][0]},
    'targeted':dict(Counter(status for status,_ in targeted.values())),
}
(out/'comparison.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2))
lines = ['# 后端全量回归逐项对照', '', '按测试全名匹配。单独复跑采用兼容版 bcrypt 4.0.1，空白表示未在该组复跑。全量计数和预期失败见验收结果。', '',
         '| 测试 | 改动前 | 改动后 | 单独复跑 | 改动后信息摘要 |','|---|---|---|---|---|']
for k in sorted(before.keys() | after.keys()):
    old, _ = before.get(k,('未收集',''))
    now, detail = after.get(k,('未收集',''))
    if old == now == 'passed':
        continue
    detail = ' '.join(detail.split()).replace('|','／').replace(str(here.parents[1]),'.')
    lines.append(f'| {k.replace("|","／")} | {old} | {now} | {targeted.get(k,("",))[0]} | {detail} |')
(here/'回归对照.md').write_text('\n'.join(lines)+'\n')
print(json.dumps(summary,ensure_ascii=False,indent=2))
