from pathlib import Path
import json,xml.etree.ElementTree as E,re
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/sales-filter-20261214'
def read(n):return {c.get('classname','')+'::'+c.get('name'):c for c in E.parse(OUT/n).iter('testcase')}
def error(c):return next((x for x in c if x.tag in ['failure','error']),None)
def state(c):return next((x.tag for x in c if x.tag in ['failure','error','skipped']),'passed')
def counts(cases):return {s:sum(state(c)==s for c in cases.values()) for s in ['passed','failure','error','skipped']}
def normalize(msg):
    return re.sub(r'0x[0-9a-f]+','0xADDR',msg.replace(str(OUT/'baseline'),'<repo>').replace(str(ROOT),'<repo>'))
before=read('baseline-all.xml');after=read('backend-all.xml');details=[]
for name,case in after.items():
    err=error(case)
    if err is None:continue
    old=error(before[name]) if name in before else None
    current=err.get('message','');previous=old.get('message','') if old is not None else None
    details.append({'case':name,'status':err.tag,'current_message':current,'baseline_message':previous,'same_reason_first_line':previous is not None and normalize(current.splitlines()[0])==normalize(previous.splitlines()[0])})
front=json.loads((OUT/'frontend-results.json').read_text());basefront=json.loads((OUT/'frontend-baseline.json').read_text())
fails=[x['file'] for x in front if x['status']=='failed'];basefails=[x['file'] for x in basefront if x['status']=='failed']
r={'backend':{'current':counts(after),'baseline':counts(before),'new_failures':[x['case'] for x in details if x['baseline_message'] is None],'different_reason_first_line':[x['case'] for x in details if not x['same_reason_first_line']],'failures':details},'frontend':{'total':len(front),'passed':len(front)-len(fails),'failures':fails,'baseline_total':len(basefront),'baseline_failures':basefails,'new_failures':list(set(fails)-set(basefails))}}
(OUT/'regression-comparison.json').write_text(json.dumps(r,ensure_ascii=False,indent=2))
lines=['# 实际回归失败清单','','完整当前与改动前同源快照均在独立临时SQLite环境运行。失败没有清零；无新增失败不等于全部通过。','','## 后端','']
for x in details:lines+=['- `'+x['case']+'`：'+x['current_message'].splitlines()[0]]
lines+=['','## 前端','']+['- `'+f+'`' for f in fails]
(ROOT/'docs/sales-filter-acceptance-20261214/回归失败清单.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:{a:b for a,b in v.items() if a!='failures'} for k,v in r.items()},ensure_ascii=False,indent=2))
