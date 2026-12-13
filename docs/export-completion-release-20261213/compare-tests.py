import os,json,re,xml.etree.ElementTree as ET
from pathlib import Path
O=Path(os.environ['QA_RELEASE_DIR'])
def load(path):
 cases=list(ET.parse(path).iter('testcase'));issues={}
 for c in cases:
  failure=c.find('failure');error=c.find('error');x=failure if failure is not None else error
  if x is not None:
   message=x.attrib.get('message','');message=re.sub(r'0x[0-9a-f]+','<address>',message)
   message=message.replace(str(O/'test-baseline'),'<source>').replace(str(O/'test-candidate'),'<source>')
   issues[c.attrib['classname']+'::'+c.attrib['name']]=message
 return len(cases),issues
bn,b=load(O/'baseline/backend-full.xml');cn,c=load(O/'candidate/backend-full.xml')
added=sorted(c.keys()-b.keys());changed=sorted(k for k in c.keys()&b.keys() if c[k]!=b[k]);removed=sorted(b.keys()-c.keys())
result={'baseline_cases':bn,'candidate_cases':cn,'added_cases':cn-bn,'new_failures':added,'changed_reasons':changed,'removed_failures':removed,'baseline_issues':b,'candidate_issues':c}
(O/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in result.items() if k not in ['baseline_issues','candidate_issues']},ensure_ascii=False,indent=2))
assert not added and not changed
