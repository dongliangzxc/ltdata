import json,xml.etree.ElementTree as ET
from pathlib import Path
root=Path(__file__).resolve().parents[2];out=root/'outputs/clean-export-specs-20261215'
def parse(name):
 tree=ET.parse(out/name); cases={}; counts={'passed':0,'failed':0,'error':0,'skipped':0}
 for t in tree.iter('testcase'):
  key=t.get('classname')+'::'+t.get('name'); state='passed';message=''
  for tag,state_name in [('failure','failed'),('error','error'),('skipped','skipped')]:
   e=t.find(tag)
   if e is not None:state=state_name;message=(e.get('message') or e.text or '')[:1500];break
  cases[key]={'state':state,'message':message};counts[state]+=1
 return counts,cases
bc,b=parse('baseline-full.xml');cc,c=parse('backend-full.xml');bad=lambda d:{k for k,v in d.items() if v['state'] in ['failed','error']}
report={'baseline':bc,'candidate':cc,'newFailures':sorted(bad(c)-bad(b)),'resolved':sorted(bad(b)-bad(c)),'unchangedFailures':[{ 'test':k,**c[k]} for k in sorted(bad(c)&bad(b))]}
(out/'test-comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2))
lines=['# 全量回归失败清单与基线对照','',f'修改前：{bc}；修改后：{cc}。','',f'新增失败：{len(report["newFailures"])}；本次修复消除：{len(report["resolved"])}；相同失败/错误：{len(report["unchangedFailures"])}。','', '基线仅替换本次exporter为保存的修改前版本，其他工作目录代码、测试、SQLite配置完全相同；不能把此对照称为正式线上全部功能基线。','','## 修复消除的复现用例','']+[f'- {k}' for k in report['resolved']]+['','## 同样失败或报错的项目','']
for row in report['unchangedFailures']:lines += [f'- `{row["test"]}`：{row["state"]}；'+row['message'].replace('\n',' ')[:550]]
(root/'docs/clean-export-specs-acceptance-20261215/全量回归失败清单.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:v for k,v in report.items() if k!='unchangedFailures'},ensure_ascii=False,indent=2))
