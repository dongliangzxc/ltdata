import json
import sys
import xml.etree.ElementTree as E
from pathlib import Path

def cases(path):
    result={}
    for t in E.parse(path).iter('testcase'):
        result[t.get('classname')+'::'+t.get('name')]=next((c.tag for c in t if c.tag in {'failure','error'}),'passed')
    return result
base,candidate=map(cases,sys.argv[1:3])
fail={k:v for k,v in candidate.items() if v!='passed'}
new={k:v for k,v in fail.items() if base.get(k)!=v}
result={'candidate_cases':len(candidate),'baseline_cases':len(base),'candidate_failures_and_errors':fail,'new_failures':new,'resolved_baseline_failures':[k for k,v in base.items() if v!='passed' and candidate.get(k)=='passed']}
Path(sys.argv[3]).write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps({'candidate':len(candidate),'baseline':len(base),'failures_and_errors':len(fail),'new_failures':new},ensure_ascii=False))
if new:raise SystemExit(1)
