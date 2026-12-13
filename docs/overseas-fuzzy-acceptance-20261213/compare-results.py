"""Compare completed candidate and pre-change baseline full-suite evidence."""
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'outputs/overseas-fuzzy-20261213'


def results(path):
    tree = ET.parse(path)
    failures = {}
    for case in tree.iter('testcase'):
        issue = case.find('failure')
        if issue is None:
            issue = case.find('error')
        if issue is not None:
            key = case.attrib['classname'] + '::' + case.attrib['name']
            failures[key] = {'message': issue.attrib.get('message', ''), 'detail': issue.text or ''}
    return tree, failures


def signature(text):
    # Baseline sources have a different absolute location; values remain intact.
    text = text.replace(str(OUT/'baseline'), str(ROOT))
    text = re.sub(r'pytest-\d+', 'pytest-RUN', text)
    text = re.sub(r'0x[0-9a-fA-F]+', '0xADDRESS', text)
    return text


current_tree, current = results(OUT / 'backend-full.xml')
baseline_tree, baseline = results(OUT / 'baseline-full.xml')
report = {
    'candidate_failures_and_errors': len(current),
    'baseline_failures_and_errors': len(baseline),
    'reproduced_in_baseline': len(set(current) & set(baseline)),
    'not_reproduced': sorted(set(current) - set(baseline)),
    'baseline_only': sorted(set(baseline) - set(current)),
    'different_failure_messages': [key for key in current.keys() & baseline.keys()
                                   if signature(current[key]['message']) != signature(baseline[key]['message'])],
    'candidate': current, 'baseline': baseline,
}
support_path = OUT/'baseline-support.xml'
if support_path.is_file():
    support_tree, support_failures = results(support_path)
    support_passed = {case.attrib['classname']+'::'+case.attrib['name']
                      for case in support_tree.iter('testcase') if case.find('failure') is None
                      and case.find('error') is None and case.find('skipped') is None}
    report['baseline_only_fixture_resolved'] = sorted(set(report['baseline_only']) & support_passed)
front = json.loads((OUT/'frontend-results.json').read_text())
front_base = json.loads((OUT/'frontend-baseline-failures.json').read_text())
report['frontend'] = {
    'total_files': len(front), 'passed_files': sum(case['status'] == 0 for case in front),
    'failed_files': [case['file'] for case in front if case['status']],
    'baseline_reproduced': [case['file'] for case in front_base if case['baseline_status']],
}
(OUT/'test-comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
print(json.dumps({key: value for key, value in report.items() if key not in {'candidate', 'baseline'}}, ensure_ascii=False, indent=2))
raise SystemExit(bool(report['not_reproduced']))
