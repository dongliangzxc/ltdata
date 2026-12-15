from pathlib import Path
import json,os,re,xml.etree.ElementTree as E
OUT=Path(os.environ['QA_RELEASE_DIR'])
def load(name):
 result={}
 for c in E.parse(OUT/name).iter('testcase'):
  child=next((x for x in c if x.tag in ['failure','error','skipped']),None)
  result[c.attrib.get('classname','')+'::'+c.attrib['name']]={'status':child.tag if child is not None else 'passed','reason':child.attrib.get('message','') if child is not None else ''}
 return result
b=load('baseline-full.xml');a=load('candidate-full.xml');assert set(b)==set(a), 'Baseline and candidate must run identical complete test selections';bad={'failure','error'}
def norm(s):
 for part in ['test-baseline','test-candidate']:s=s.replace(str(OUT/part),'<tested-source>')
 return re.sub(r'luotu-ds41-tests-[^/\s]+','luotu-ds41-tests-TEMP',s)
r={'baseline':{s:sum(x['status']==s for x in b.values()) for s in ['passed','failure','error','skipped']},'candidate':{s:sum(x['status']==s for x in a.values()) for s in ['passed','failure','error','skipped']},'cases':len(a),'new_failures':{k:v for k,v in a.items() if v['status'] in bad and b.get(k,{}).get('status') not in bad},'changed_reasons':{k:{'before':b[k],'after':v} for k,v in a.items() if v['status'] in bad and k in b and norm(v['reason'])!=norm(b[k]['reason'])},'fixed':[k for k,v in a.items() if v['status']=='passed' and b.get(k,{}).get('status') in bad],'remaining':{k:v for k,v in a.items() if v['status'] in bad}}
(OUT/'test-comparison.json').write_text(json.dumps(r,ensure_ascii=False,indent=2));print(json.dumps({k:r[k] for k in ['baseline','candidate','cases','new_failures','changed_reasons']},ensure_ascii=False,indent=2))
assert not r['new_failures'] and not r['changed_reasons']
