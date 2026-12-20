"""Match tests by name across the production and candidate JUnit reports."""
import json, re, sys
from pathlib import Path
from collections import Counter
import xml.etree.ElementTree as ET
o=Path(sys.argv[1])
renames={
    'tests.test_match_api::test_sales_coefficient_persistence_precision_matches_api_limit':
        'tests.test_match_api::test_sales_coefficient_persistence_precision_supports_dynamic_range',
    'tests.test_match_api::test_patch_coefficient_validation_rejects_out_of_range_and_accepts_zero':
        'tests.test_match_api::test_patch_coefficient_validation_uses_adjusted_sales_storage_limit',
}
def load(path):
    result={}
    for case in ET.parse(path).iter('testcase'):
        name=case.get("classname")+"::"+case.get("name")
        name=renames.get(name,name)
        child=next((c for c in case if c.tag in ('failure','error','skipped')),None)
        msg=child.get('message','') if child is not None else ''
        msg=re.sub(r'/private/tmp/luotu-[^/\s]+/backend/', '<backend>/',msg)
        msg=re.sub(r'luotu-ds41-tests-[^/\s]+','luotu-ds41-tests-TEMP',msg)
        assert name not in result,name
        result[name]=[child.tag if child is not None else 'passed',msg]
    return result

b,a=load(o/'baseline.xml'),load(o/'candidate-full.xml')
bad=('failure','error')
report=dict(base=Counter(v[0] for v in b.values()), candidate=Counter(v[0] for v in a.values()),
            renames=renames,removed=sorted(b.keys()-a.keys()),added={k:a[k][0] for k in sorted(a.keys()-b.keys())},
            new_failures=[k for k in a if a[k][0] in bad and b.get(k,[''])[0] not in bad],
            changed={k:[b[k],a[k]] for k in a.keys()&b.keys() if b[k]!=a[k] and a[k][0]!='passed'},
            failures={k:v for k,v in a.items() if v[0] in bad})
(o/'comparison.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
print({k:v for k,v in report.items() if k not in ('failures','changed')})
print("changed cases",list(report['changed']))
assert not any(report[k] for k in ('removed','new_failures','changed'))
assert len(report['added'])>=14 and set(report['added'].values())=={'passed'}
assert all(a[k][0]=='passed' for k in renames.values())
