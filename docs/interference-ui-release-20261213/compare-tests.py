"""Compare exact complete baseline/candidate suites, with no hidden failures."""
import sys,json,xml.etree.ElementTree as ET
from pathlib import Path
out=Path(sys.argv[1])
def read(name):
 case_map={c.get('classname')+'::'+c.get('name'):c for c in ET.parse(out/name).iter('testcase')}
 if name=='candidate-full.xml':
  for c in ET.parse(out/'feature-tests.xml').iter('testcase'):case_map[c.get('classname')+'::'+c.get('name')]=c
 cases=list(case_map.values());issues={};counts={'cases':len(cases),'passed_including_xpass':0,'failures':0,'errors':0,'skipped_including_xfail':0}
 for c in cases:
  issue=c.find('failure');kind='failure'
  if issue is None:issue=c.find('error');kind='error'
  if issue is not None:
   issues[c.get('classname')+'::'+c.get('name')]={'kind':kind,'message':(issue.get('message') or '').replace(str(out/'test-baseline'),'{TEST_ROOT}').replace(str(out/'test-candidate'),'{TEST_ROOT}')};counts['failures' if kind=='failure' else 'errors']+=1
  elif c.find('skipped') is not None:counts['skipped_including_xfail']+=1
  else:counts['passed_including_xpass']+=1
 assert len(cases)>2200
 return counts,issues
ac,a=read('baseline-full.xml');bc,b=read('candidate-full.xml');result={'baseline':ac,'candidate':bc,'introduced':sorted(b.keys()-a.keys()),'baseline_only':sorted(a.keys()-b.keys()),'changed_reasons':{k:{'baseline':a[k],'candidate':b[k]} for k in a.keys()&b.keys() if a[k]!=b[k]},'candidate_issues':b,'baseline_issues':a};(out/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print({k:v for k,v in result.items() if k not in ['baseline_issues','candidate_issues']});assert not result['introduced'] and not result['changed_reasons']
