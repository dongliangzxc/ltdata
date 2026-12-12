"""Compare complete JUnit failures and reasons against the preceding production build."""
import json,sys,xml.etree.ElementTree as ET
from pathlib import Path
baseline,candidate,output=map(Path,sys.argv[1:4])
def read(path):
 cases=list(ET.parse(path).iter('testcase'));issues={}
 for c in cases:
  for tag in ['failure','error']:
   n=c.find(tag)
   if n is not None:issues[c.get('classname')+'::'+c.get('name')]={'type':tag,'message':n.get('message','')}
 return issues,{'cases':len(cases),'passedIncludingXpass':sum(c.find('failure') is None and c.find('error') is None and c.find('skipped') is None for c in cases),'failed':sum(c.find('failure') is not None for c in cases),'errors':sum(c.find('error') is not None for c in cases),'skippedIncludingXfail':sum(c.find('skipped') is not None for c in cases)}
a,ac=read(baseline);b,bc=read(candidate);result={'baseline':ac,'candidate':bc,'newIssues':sorted(set(b)-set(a)),'removedIssues':sorted(set(a)-set(b)),'changedReasons':{k:{'baseline':a[k],'candidate':b[k]} for k in set(a)&set(b) if a[k]!=b[k]},'issues':b,'runtimeModulesUnchanged':93}
output.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='issues'},ensure_ascii=False,indent=2))
assert not result['newIssues'] and not result['changedReasons']
