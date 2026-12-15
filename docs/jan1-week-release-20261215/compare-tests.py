from pathlib import Path
import os,json,xml.etree.ElementTree as E,re
out=Path(os.environ['QA_RELEASE_DIR'])
def parse(name):
 result={}
 for c in E.parse(out/name).iter('testcase'):
  result[c.get('classname','')+'::'+c.get('name','')]={'state':next((x.tag for x in c if x.tag in ['failure','error','skipped']),'passed'),'message':next((x.get('message','') for x in c if x.tag in ['failure','error']),'')}
 return result
norm=lambda s:re.sub(r'0x[0-9a-f]+','0xADDR',s.splitlines()[0] if s else '')
before,after=parse('baseline-full.xml'),parse('candidate-full.xml')
failures=[];new=[];changed=[]
for name,case in after.items():
 if case['state'] not in ['failure','error']:continue
 old=before.get(name,{})
 detail={'case':name,**case,'before':old};failures.append(detail)
 if old.get('state')!=case['state']:new.append(name)
 elif norm(old.get('message',''))!=norm(case['message']):changed.append(name)
count=lambda r:{s:sum(x['state']==s for x in r.values()) for s in ['passed','failure','error','skipped']}
report={'baseline':count(before),'candidate':count(after),'new_failures':new,'changed_reasons':changed,'failures':failures,'fixed_cases':[n for n,c in after.items() if c['state']=='passed' and before.get(n,{}).get('state') in ['failure','error']]}
(out/'test-comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in report.items() if k not in ['failures','fixed_cases']},ensure_ascii=False,indent=2))
assert not new and not changed
