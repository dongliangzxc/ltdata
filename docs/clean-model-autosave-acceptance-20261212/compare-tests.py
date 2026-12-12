import json,xml.etree.ElementTree as ET,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/clean-model-autosave-20261212'
def read(name):
 p=OUT/name
 if not p.exists():return {'pending':True}
 tree=ET.parse(p); cases=tree.findall('.//testcase'); failures={}
 for c in cases:
  for tag in ['failure','error']:
   e=c.find(tag)
   if e is not None:failures[c.get('classname')+'::'+c.get('name')]={'type':tag,'message':e.get('message')}
 return {'cases':len(cases),'failed':sum(x['type']=='failure' for x in failures.values()),'errors':sum(x['type']=='error' for x in failures.values()),'skipped':sum(c.find('skipped') is not None for c in cases),'failures':failures}
report={k:read(v) for k,v in {'related':'backend-tests.xml','full':'backend-full.xml','earlierSourceSnapshot':'backend-baseline-full.xml'}.items()}
a=report['full'].get('failures',{});b=report['earlierSourceSnapshot'].get('failures',{})
report['earlierSourceComparison']={'onlyFull':sorted(a.keys()-b.keys()),'onlyEarlier':sorted(b.keys()-a.keys()),'common':len(a.keys()&b.keys()),'caveat':'Concurrent work changed backend sources. Earlier/full results are diagnostic comparisons, not an exact before/after guarantee for all workspace changes. This task changes no backend source.'}
(OUT/'test-comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
print(json.dumps({k:{x:y for x,y in v.items() if x!='failures'} for k,v in report.items()},ensure_ascii=False,indent=2))
