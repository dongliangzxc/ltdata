"""Compare same-source baseline/current results; preserve remaining failure details."""
from pathlib import Path
import json, re, xml.etree.ElementTree as E
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/filtered-actions-20261214'
def cases(file):
    result={}
    for c in E.parse(OUT/file).iter('testcase'):
        failure=next((x for x in c if x.tag in ['failure','error','skipped']),None)
        result[c.attrib.get('classname','')+'::'+c.attrib['name']]={'state':failure.tag if failure is not None else 'passed','message':failure.attrib.get('message','') if failure is not None else ''}
    return result
before=cases('baseline-backend.xml');after=cases('full-backend.xml')
def norm(message):
    message=message.replace(str(OUT/'baseline/backend'),'<backend>').replace(str(ROOT/'backend'),'<backend>')
    return re.sub(r'luotu-ds41-tests-[^/\s]+','luotu-ds41-tests-TEMP',message)
bad={'failure','error'}
result={'baseline_counts':{s:sum(v['state']==s for v in before.values()) for s in ['passed','failure','error','skipped']},'current_counts':{s:sum(v['state']==s for v in after.values()) for s in ['passed','failure','error','skipped']},'new_failures':{k:v for k,v in after.items() if v['state'] in bad and before.get(k,{}).get('state') not in bad},'changed_failure_messages':{k:{'before':before[k],'after':v} for k,v in after.items() if v['state'] in bad and k in before and norm(v['message'])!=norm(before[k]['message'])},'remaining_failures':{k:v for k,v in after.items() if v['state'] in bad},'new_passing_cases':[k for k,v in after.items() if k not in before and v['state']=='passed']}
(OUT/'regression-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
for k in ['baseline_counts','current_counts','new_failures','changed_failure_messages']:print(k,json.dumps(result[k],ensure_ascii=False))
print('new_passing_cases',len(result['new_passing_cases']))
