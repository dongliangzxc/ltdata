import json,os,xml.etree.ElementTree as ET
from pathlib import Path
OUT=Path(os.environ['QA_RELEASE_DIR'])
def read(path):
 cases=list(ET.parse(path).iter('testcase'));issues={}
 for case in cases:
  issue=case.find('failure')
  if issue is None:issue=case.find('error')
  if issue is not None:issues[case.get('classname')+'::'+case.get('name')]={'type':issue.tag,'message':issue.get('message','').replace(str(OUT/'test-baseline'),'{TEST_ROOT}').replace(str(OUT/'test-candidate'),'{TEST_ROOT}').replace('/Users/linli04/Downloads/luotu/outputs/clean-multi-search-release-20261213/test-candidate','{TEST_ROOT}').replace('/Users/linli04/Downloads/luotu/outputs/amazon-fourth-row-release-20261213/candidate-backend','{TEST_ROOT}').replace('/Users/linli04/Downloads/luotu/outputs/amazon-fourth-row-release-20261213/baseline-backend','{TEST_ROOT}')}
 return issues,{'cases':len(cases),'passed_including_xpass':sum(c.find('failure') is None and c.find('error') is None and c.find('skipped') is None for c in cases),'failures':sum(c.find('failure') is not None for c in cases),'errors':sum(c.find('error') is not None for c in cases),'skipped_including_xfail':sum(c.find('skipped') is not None for c in cases)}
baseline,bcounts=read(OUT/'baseline-full.xml');candidate,ccounts=read(OUT/'candidate-full.xml')
result={'baseline':bcounts,'candidate':ccounts,'introduced':sorted(set(candidate)-set(baseline)),'baseline_only':sorted(set(baseline)-set(candidate)),'changed_reasons':{key:{'baseline':baseline[key],'candidate':candidate[key]} for key in set(candidate)&set(baseline) if baseline[key]!=candidate[key]},'candidate_issues':candidate,'baseline_issues':baseline}
(OUT/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print({k:v for k,v in result.items() if k not in ['candidate_issues','baseline_issues']})
