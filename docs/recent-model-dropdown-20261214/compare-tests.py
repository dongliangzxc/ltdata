"""Compare the complete unchanged production backend with its previous complete run."""
import json,sys,xml.etree.ElementTree as ET
from pathlib import Path
out=Path(sys.argv[1]);prior=Path(sys.argv[2])
def read(paths):
 cases={}
 for path in paths:
  for c in ET.parse(path).iter('testcase'):cases[c.get('classname')+'::'+c.get('name')]=c
 issues={};counts={'cases':len(cases),'passed_including_xpass':0,'failures':0,'errors':0,'skipped_including_xfail':0}
 for name,c in cases.items():
  kind='failure';issue=c.find(kind)
  if issue is None:kind='error';issue=c.find(kind)
  if issue is not None:
   message=issue.get('message') or ''
   for root in [str(out),str(prior),str(Path(__file__).resolve().parents[2])]:message=message.replace(root,'{ROOT}')
   issues[name]={'kind':kind,'message':message};counts['failures' if kind=='failure' else 'errors']+=1
  elif c.find('skipped') is not None:counts['skipped_including_xfail']+=1
  else:counts['passed_including_xpass']+=1
 return counts,issues
baseline_paths=[prior/'candidate-full.xml' if (prior/'candidate-full.xml').exists() else prior/'candidate/backend-full.xml']
if (prior/'feature-tests.xml').exists():baseline_paths.append(prior/'feature-tests.xml')
if (out/'baseline-fixture-retry.xml').exists():baseline_paths.append(out/'baseline-fixture-retry.xml')
a,ai=read(baseline_paths);b,bi=read([out/'candidate-full.xml'])
result={'baseline_fixture_retry':str(out/'baseline-fixture-retry.xml'),'baseline':a,'candidate':b,'introduced':sorted(bi.keys()-ai.keys()),'baseline_only':sorted(ai.keys()-bi.keys()),'changed_reasons':{name:{'baseline':ai[name],'candidate':bi[name]} for name in ai.keys()&bi.keys() if ai[name]!=bi[name]},'candidate_issues':bi,'baseline_issues':ai}
(out/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print({k:v for k,v in result.items() if not k.endswith('_issues')})
assert a['cases']==b['cases'] and not result['introduced'] and not result['changed_reasons'] and not result['baseline_only']
