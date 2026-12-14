import os,json,re,xml.etree.ElementTree as E
from pathlib import Path
O=Path(os.environ['QA_RELEASE_DIR'])
def load(name):
 cases=list(E.parse(O/name).iter('testcase'));issues={};counts={}
 for c in cases:
  f=next((x for x in c if x.tag in ['failure','error']),None)
  state=f.tag if f is not None else 'skipped' if c.find('skipped') is not None else 'passed';counts[state]=counts.get(state,0)+1
  if f is not None:
   message=re.sub(r'0x[0-9a-fA-F]+','<address>',f.attrib.get('message',''))
   message=message.replace(str(O/'test-baseline'),'<source>').replace(str(O/'test-candidate'),'<source>')
   issues[c.attrib.get('classname','')+'::'+c.attrib['name']]=message
 return cases,issues,counts
bc,b,bn=load('backend-baseline.xml');cc,c,cn=load('backend-candidate.xml')
r={'baseline_cases':len(bc),'candidate_cases':len(cc),'baseline_counts':bn,'candidate_counts':cn,'new_failures':sorted(c.keys()-b.keys()),'changed_reasons':sorted(k for k in c.keys()&b.keys() if c[k]!=b[k]),'fixed':sorted(b.keys()-c.keys()),'remaining':c}
(O/'test-comparison.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in r.items() if k not in ['remaining','fixed']},ensure_ascii=False,indent=2));assert not r['new_failures'] and not r['changed_reasons']
