import os,json,xml.etree.ElementTree as E
from pathlib import Path
O=Path(os.environ['QA_RELEASE_DIR'])
def read(file):
 cases=list(E.parse(O/file).iter('testcase'));issues={}
 assert len(cases)>1500
 for c in cases:
  for kind in ['failure','error']:
   issue=c.find(kind)
   if issue is not None:issues[c.get('classname')+'::'+c.get('name')]={'type':kind,'message':issue.get('message')}
 return issues,{'cases':len(cases),'passed_including_xpass':sum(c.find('failure') is None and c.find('error') is None and c.find('skipped') is None for c in cases),'failures':sum(c.find('failure') is not None for c in cases),'errors':sum(c.find('error') is not None for c in cases),'skipped_including_xfail':sum(c.find('skipped') is not None for c in cases)}
a,ac=read('baseline-full.xml');b,bc=read('candidate-full.xml');result={'baseline':ac,'candidate':bc,'introduced':sorted(b.keys()-a.keys()),'baseline_only':sorted(a.keys()-b.keys()),'changed_reasons':{k:{'baseline':a[k],'candidate':b[k]} for k in a.keys()&b.keys() if a[k]!=b[k]},'candidate_issues':b,'baseline_issues':a};(O/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print({k:v for k,v in result.items() if k not in ['baseline_issues','candidate_issues']});assert not result['introduced'] and not result['changed_reasons']
