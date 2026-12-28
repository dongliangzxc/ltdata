"""Compare JUnit results by test ID, reporting full and subsequent targeted runs separately."""
from collections import Counter
from pathlib import Path
import sys
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[2] / 'outputs/attribute-check-20261228'


def read(file):
    return {
        f"{case.get('classname')}::{case.get('name')}":
        next((kind for kind in ('failure', 'error', 'skipped') if case.find(kind) is not None), 'passed')
        for case in ET.parse(file).iter('testcase')
    }


def failures(results):
    return {name for name, status in results.items() if status in ('failure', 'error')}


baseline = read(root / 'baseline/backend-full.xml')
current = read(root / (sys.argv[1] if len(sys.argv) > 1 else 'final/full.xml'))
original = failures(baseline)
print('基线', dict(Counter(baseline.values())))
print('全量', dict(Counter(current.values())))
print('全量相较基线多出的失败', *sorted(failures(current) - original), sep='\n')
for path in sys.argv[2:]:
    latest = read(root / path)
    print(path, dict(Counter(latest.values())))
    current.update(latest)
print('按用例取最后一次结果', dict(Counter(current.values())))
unresolved = failures(current)
for label, items in [('仍新增失败', unresolved - original), ('两次均失败', unresolved & original),
                     ('基线失败本次通过', {x for x in original if current.get(x) == 'passed'}),
                     ('基线失败本次不再收集', original - current.keys()),
                     ('本次跳过或预期失败', {x for x, v in current.items() if v == 'skipped'})]:
    print(label, len(items))
    for test in sorted(items):
        print(' ', test)
