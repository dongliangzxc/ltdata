from pathlib import Path
import xml.etree.ElementTree as E,json,re
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/jan1-week-20261214'
def read(name):
    result={}
    for c in E.parse(OUT/name).iter('testcase'):
        key=c.get('classname','')+'::'+c.get('name','')
        result[key]={'status':next((x.tag for x in c if x.tag in ['failure','error','skipped']),'passed'),'message':next((x.get('message','') for x in c if x.tag in ['failure','error']),'')}
    return result
before,after=read('baseline-full.xml'),read('backend-full.xml')
counts=lambda rows:{s:sum(c['status']==s for c in rows.values()) for s in ['passed','failure','error','skipped']}
failures=[]
for k,v in after.items():
    if v['status'] not in ['failure','error']:continue
    old=before.get(k,{})
    norm=lambda s:re.sub(r'0x[0-9a-f]+','0xADDR',s.splitlines()[0] if s else '')
    failures.append({'case':k,**v,'baseline':old,'same_first_line':norm(v['message'])==norm(old.get('message',''))})
new=[x['case'] for x in failures if x['baseline'].get('status') not in ['failure','error']]
front=json.loads((OUT/'frontend-results.json').read_text())
r={'current':counts(after),'baseline_iso':counts(before),'new_failures':new,'failures':failures,'new_rule_cases_failing_under_iso':[k for k,v in before.items() if k.startswith('tests.test_jan1_year_weeks') and v['status']=='failure'],'frontend':{'total':len(front),'failed':[x['file'] for x in front if x['status']!=0]}}
(OUT/'regression-comparison.json').write_text(json.dumps(r,ensure_ascii=False,indent=2))
lines=['# 全量回归实际失败清单','','当前与ISO规则对照均使用临时SQLite主/分析库；只回退周计算与年周合法性验证，不回退项目其他既有工作。下列失败不代表已全部修复。','','当前：'+str(r['current'])+'；ISO对照：'+str(r['baseline_iso'])+'。','','新增失败：'+str(new),'']
for f in failures:lines += ['- `'+f['case']+'`：'+f['message'].splitlines()[0]+'（对照'+f['baseline'].get('status','missing')+'，首行原因'+('相同' if f['same_first_line'] else '不同，见JSON全文')+'）']
(ROOT/'docs/jan1-week-acceptance-20261214/回归失败清单.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:v for k,v in r.items() if k!='failures'},ensure_ascii=False,indent=2))
