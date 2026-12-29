from pathlib import Path
from collections import Counter
import json, os, xml.etree.ElementTree as ET

out=Path(os.environ.get('QA_OUTPUT_DIR',Path(__file__).resolve().parents[2]/'outputs/history-placeholder-20261229'))
def read(name):
    result={}
    for case in ET.parse(out/(name+'.xml')).iter('testcase'):
        key=case.get('classname')+'::'+case.get('name')
        status=next((s for s in ('error','failure','skipped') if case.find(s) is not None),'pass')
        result[key]=status
    return result

for before,after in [('baseline','after'),('full-before','full')]:
    if not (out/(before+'.xml')).exists() or not (out/(after+'.xml')).exists():
        continue
    a,b=read(before),read(after)
    change={k:(a.get(k),b.get(k)) for k in sorted(set(a)|set(b)) if a.get(k)!=b.get(k)}
    diff={'before':Counter(a.values()),'after':Counter(b.values()),'changed':change,
          'nonpassing':{k:v for k,v in b.items() if v!='pass'}}
    print(before, diff['before'],after,diff['after'],change)
    (out/(after+'-comparison.json')).write_text(json.dumps(diff,ensure_ascii=False,indent=2))
