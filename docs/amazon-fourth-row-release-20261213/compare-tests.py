"""Replay known production failures, then compare exact candidate names/messages."""
import json,sys,subprocess,xml.etree.ElementTree as ET
from pathlib import Path
OUT=Path(sys.argv[1]).resolve()

def failures(path):
 result={}
 for case in ET.parse(path).iter('testcase'):
  issue=case.find('failure')
  if issue is None:issue=case.find('error')
  if issue is not None:result[case.attrib['classname']+'::'+case.attrib['name']]={'kind':issue.tag,'message':issue.attrib.get('message','')}
 return result

if len(sys.argv)>2:
 known=failures(Path(sys.argv[2]));targets=[module.replace('.', '/')+'.py::'+name for module,name in (key.split('::',1) for key in known)]
 runner=Path(__file__).resolve().parents[1]/'amazon-fourth-row-acceptance-20261213/run-tests.py'
 with (OUT/'baseline-failures.log').open('w') as log:
  subprocess.run([sys.executable,str(runner),str(OUT/'baseline-backend'),str(OUT/'baseline-failures.xml'),*targets],stdout=log,stderr=subprocess.STDOUT)
 print('Replayed known failures:',len(known))
else:
 current=failures(OUT/'backend-candidate.xml');base=failures(OUT/'baseline-issues-with-order.xml')
 differences={key:{'candidate':value,'baseline':base.get(key)} for key,value in current.items() if value!=base.get(key)}
 result={'candidate_issues':len(current),'baseline_issues':len(base),'new_or_changed':differences,'candidate':current,'baseline':base}
 (OUT/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print('candidate issues',len(current),'baseline',len(base),'new/changed',len(differences));sys.exit(bool(differences))
