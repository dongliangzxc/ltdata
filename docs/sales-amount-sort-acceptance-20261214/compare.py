"""Compare failure identities and retain complete failure evidence."""
from pathlib import Path
import json,re,xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/sales-amount-sort-20261214'
def suite(name):
 tree=ET.parse(OUT/name);cases=tree.findall('.//testcase');result={}
 for c in cases:
  failure=c.find('failure');error=c.find('error');node=failure if failure is not None else error
  result[c.attrib['classname']+'::'+c.attrib['name']]={'status':'failed' if node is not None else 'skipped' if c.find('skipped') is not None else 'passed','detail':node.text if node is not None else ''}
 return result
def stats(c):return {s:sum(r['status']==s for r in c.values()) for s in ['passed','failed','skipped']}
a,b=suite('backend-all.xml'),suite('baseline-all.xml')
failed=lambda x:{k for k,v in x.items() if v['status']=='failed'}
fna,fnb=failed(a),failed(b)
terminal=lambda name:next(line for line in reversed((OUT/name).read_text().splitlines()) if re.search(r'\d+ passed',line) and 'warnings' in line)
front=json.loads((OUT/'frontend-results.json').read_text());frontbase=json.loads((OUT/'frontend-baseline.json').read_text())
ff=lambda a:{r['file'] for r in a if r['status']=='failed'}
result={'backend':{'current':stats(a),'baseline':stats(b),'currentTerminalSummary':terminal('backend-all.log'),'baselineTerminalSummary':terminal('baseline-all.log'),'newFailures':sorted(fna-fnb),'resolvedFailures':sorted(fnb-fna),'existingFailures':sorted(fna&fnb),'failureDetails':{k:a[k] for k in sorted(fna)}},'frontend':{'current':{'total':len(front),'passed':len(front)-len(ff(front)),'failed':len(ff(front))},'baseline':{'total':len(frontbase),'passed':len(frontbase)-len(ff(frontbase)),'failed':len(ff(frontbase))},'newFailures':sorted(ff(front)-ff(frontbase)),'resolvedFailures':sorted(ff(frontbase)-ff(front)),'existingFailures':sorted(ff(front)&ff(frontbase)),'failureDetails':{r['file']:r['output'] for r in front if r['status']=='failed'}},'finalRelated':{}}
for name in ['related-final.xml','review-clean-final.xml']:
 c=suite(name);result['finalRelated'][name]={'stats':stats(c),'newFailuresVsBaseline':sorted(failed(c)-fnb),'failures':sorted(failed(c))}
(OUT/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
lines=['# 回归失败清单','', '基线来自本次开始前后端同源副本；前端在本次过程中复制已有工作区并移除销售额变更，手册在基线副本独立同步，避免与当前文档串读。未以Git HEAD代替已有工作区。','']
for kind in ['backend','frontend']:
 r=result[kind];lines+=['## '+kind,'',f'当前：{r["current"]}；基线：{r["baseline"]}。新增失败：{r["newFailures"]}。','']
 for k in r['existingFailures']:lines+=['- '+k]
 lines+=['']
lines+=['后端终端精确汇总（上表XML passed包含xpassed，skipped包含xfail，failed合并失败与错误）：',result['backend']['currentTerminalSummary'],result['backend']['baselineTerminalSummary'],'','前端基线与当前之间还有其他并行工作区改动；已消失的3项旧失败不归因于本次销售额功能。','']
lines+=['## 最终关联模块复验','',json.dumps(result['finalRelated'],ensure_ascii=False,indent=2),'','完整错误详情、JUnit及日志位于outputs/sales-amount-sort-20261214。全量执行在开发中启动；最终去重查询补强后，重新执行全部直接关联模块，并以finalRelated结果交付。全量既有失败未修复，因此未提交或部署。']
(ROOT/'docs/sales-amount-sort-acceptance-20261214/回归失败清单.md').write_text('\n'.join(lines)+'\n')
print(json.dumps({k:{kk:vv for kk,vv in v.items() if kk not in ['failureDetails','existingFailures']} for k,v in result.items()},ensure_ascii=False,indent=2))
