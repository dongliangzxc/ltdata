from pathlib import Path
import xml.etree.ElementTree as ET
import json,re
import os
o=Path(os.environ["O"]).resolve()
def load(name):
    result={}
    for c in ET.parse(o/name).iter('testcase'):
        child=next((x for x in c if x.tag in ['failure','error','skipped']),None)
        k=c.attrib['classname']+'::'+c.attrib['name']
        assert k not in result
        reason=child.attrib.get('message','') if child is not None else ''
        for key in ('baseline/backend','test-candidate'):
            reason=reason.replace(str(o/key),'<backend>')
        for path in (os.environ['W']+'/backend', '/private/tmp/luotu-clean-brand-only-20261220/backend', '/private/tmp/luotu-review-fields-v3-20261220/backend', '/private/tmp/luotu-review-fields-v2-20261220/backend', '/private/tmp/luotu-review-fields-20261220/backend', '/private/tmp/luotu-review-sales-20261220/backend', str(o.parent/'camera-export-release-20261218/test-candidate')):
            reason=reason.replace(path,'<backend>')
        reason=re.sub(r'luotu-ds41-tests-[^/\s]+','luotu-ds41-tests-TEMP',reason)
        result[k]={'status':child.tag if child is not None else 'passed','reason':reason}
    return result
b=load('baseline.xml')
a=load('candidate-full.xml')
bad=['failure','error']
def stats(rows):return {k:sum(v['status']==k for v in rows.values()) for k in [*bad,'passed','skipped']}
result=dict(baseline=stats(b),candidate=stats(a),new_cases=sorted(a.keys()-b.keys()),removed=sorted(b.keys()-a.keys()),new_failures={k:v for k,v in a.items() if v['status'] in bad and b.get(k,{}).get('status') not in bad},changed_reasons={k:[b[k],v] for k,v in a.items() if k in b and v['status'] in bad and b[k]!=v},remaining={k:v for k,v in a.items() if v['status'] in bad},status_changes={k:[b[k]['status'],v['status']] for k,v in a.items() if k in b and b[k]['status']!=v['status']})
(o/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print({k:v for k,v in result.items() if k not in ('remaining','new_cases')})
assert len(result['new_cases'])==3 and all(a[k]['status']=='passed' for k in result['new_cases'])
assert not any(result[k] for k in ('removed','new_failures','changed_reasons'))

assert not result['status_changes']
assert len(b)==2659 and all('test_models_api_category::test_clean_model_' in name for name in result['new_cases'])
