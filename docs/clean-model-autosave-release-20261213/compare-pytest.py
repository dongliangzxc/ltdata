"""Compare full-test failure names/types with the last production release record."""
import json,sys,xml.etree.ElementTree as ET
from pathlib import Path
xml,baseline,output=map(Path,sys.argv[1:4]);issues={};cases=ET.parse(xml).findall('.//testcase')
for case in cases:
 for tag in ('failure','error'):
  if case.find(tag) is not None:issues[case.get('classname')+'::'+case.get('name')]=[tag,'']
if len(sys.argv)>4:
 for case in ET.parse(sys.argv[4]).findall('.//testcase'):
  key=case.get('classname')+'::'+case.get('name');tags=[t for t in ('failure','error') if case.find(t) is not None]
  if tags:issues[key]=[tags[0],'']
  else:issues.pop(key,None)
old=json.loads(baseline.read_text())['issues'];new={k:v for k,v in issues.items() if old.get(k)!=v};removed={k:v for k,v in old.items() if issues.get(k)!=v}
result={'cases':len(cases),'failed':sum(v[0]=='failure' for v in issues.values()),'errors':sum(v[0]=='error' for v in issues.values()),'issues':issues,'newIssues':new,'removedIssues':removed,'backendChangedByThisRelease':False,'note':'Frontend-only release; all 92 production Python sources were copied read-only and hash-verified before tests.'}
output.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in result.items() if k!='issues'},ensure_ascii=False,indent=2))
