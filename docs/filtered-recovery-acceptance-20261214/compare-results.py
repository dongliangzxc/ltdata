from pathlib import Path
import json, xml.etree.ElementTree as E
OUT=Path(__file__).resolve().parents[2]/'outputs/filtered-recovery-20261214'
def load(name):
    tree=E.parse(OUT/name)
    cases={c.attrib.get('classname','')+'::'+c.attrib['name']:next((x.tag for x in c if x.tag in ['failure','error','skipped']),'passed') for c in tree.iter('testcase')}
    return cases
before=load('baseline-all.xml');after=load('full-backend.xml')
new={k:{'before':before.get(k),'after':v} for k,v in after.items() if v in ['failure','error'] and before.get(k) not in ['failure','error']}
fixed=[k for k,v in after.items() if v=='passed' and before.get(k) in ['failure','error']]
r={'new_failures':new,'fixed':fixed,'baseline_counts':{s:list(before.values()).count(s) for s in set(before.values())},'current_counts':{s:list(after.values()).count(s) for s in set(after.values())},'remaining_failures':[k for k,v in after.items() if v in ['failure','error']]}
(OUT/'regression-comparison.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));print(json.dumps(r,ensure_ascii=False,indent=2))
