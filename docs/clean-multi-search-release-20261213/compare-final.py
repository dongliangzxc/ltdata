"""Compare all executed cases, overlaying retries after missing test resources were filled."""
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path

OUT=Path(os.environ['QA_RELEASE_DIR'])
def read(mode):
    cases={}
    for file in [OUT/f'{mode}-full.xml',OUT/f'{mode}-resource-retry.xml']:
        for case in ET.parse(file).iter('testcase'):
            cases[case.get('classname')+'::'+case.get('name')]=case
    issues={}
    for name,case in cases.items():
        issue=case.find('failure')
        if issue is None:issue=case.find('error')
        if issue is not None:
            message=issue.get('message','').replace(str(OUT/f'test-{mode}'),'{TEST_ROOT}')
            issues[name]={'type':issue.tag,'message':message}
    counts={'cases':len(cases),'passed_including_xpass':sum(c.find('failure') is None and c.find('error') is None and c.find('skipped') is None for c in cases.values()),
            'failures':sum(c.find('failure') is not None for c in cases.values()),'errors':sum(c.find('error') is not None for c in cases.values()),
            'skipped_including_xfail':sum(c.find('skipped') is not None for c in cases.values())}
    return cases,issues,counts
base,bi,bc=read('baseline');candidate,ci,cc=read('candidate')
own={k:v for k,v in candidate.items() if k.startswith('tests.test_review_multi_search::')}
assert len(own)==118 and all(c.find('failure') is None and c.find('error') is None for c in own.values())
result={'baseline':bc,'candidate':cc,'introduced':sorted(set(ci)-set(bi)),
        'baseline_only':sorted(set(bi)-set(ci)),
        'changed_reasons':{key:{'baseline':bi[key],'candidate':ci[key]} for key in ci.keys()&bi.keys() if bi[key]!=ci[key]},
        'new_feature_passed':len(own),'baseline_issues':bi,'candidate_issues':ci,
        'note':'Full case sets executed; 20 missing-Alembic resource cases retried after exact-version fixtures were copied; only test-root path prefixes normalized.'}
(OUT/'test-comparison-final.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({k:v for k,v in result.items() if k not in ['baseline_issues','candidate_issues']},ensure_ascii=False,indent=2))
assert not result['introduced'] and not result['changed_reasons']
