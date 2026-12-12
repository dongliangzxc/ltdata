import json,sys,xml.etree.ElementTree as E
from pathlib import Path
def result(path):
 cases=E.parse(path).findall('.//testcase')
 issues={c.get('classname')+'::'+c.get('name'):next(t for t in ['failure','error'] if c.find(t) is not None) for c in cases if any(c.find(t) is not None for t in ['failure','error'])}
 return cases,issues
base,expected=result(sys.argv[1]);cases,actual=result(sys.argv[2]);new={k:v for k,v in actual.items() if expected.get(k)!=v}
r={'cases':len(cases),'baselineCases':len(base),'failures':sum(v=='failure' for v in actual.values()),'errors':sum(v=='error' for v in actual.values()),'issues':{k:[v,''] for k,v in actual.items()},'newIssues':new,'resolved':[k for k in expected if k not in actual],'backendChangedByThisRelease':False}
Path(sys.argv[3]).write_text(json.dumps(r,ensure_ascii=False,indent=2));print({k:v for k,v in r.items() if k!='issues'});assert not new,new
