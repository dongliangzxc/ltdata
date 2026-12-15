"""Render delivery report only after the final real-browser and SQL checks pass."""
from pathlib import Path
import json,hashlib,difflib
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/sales-amount-sort-20261214';B=OUT/'browser-verified'
compare=json.loads((OUT/'test-comparison.json').read_text());browser=json.loads((B/'browser-results.json').read_text());data=json.loads((B/'data-results.json').read_text())
assert len(browser['checks'])==9 and all(r['status']=='passed' for r in browser['checks'])
assert not browser['pageErrors'] and not browser['serverErrors']
assert all(r['passed'] for r in data)
assert (B/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
files=['backend/app/api/match_api.py','backend/app/api/rules_api.py','backend/tests/test_match_sales_amount_sort.py','frontend/src/pages/Match/index.tsx','frontend/src/services/api.ts','frontend/src/pages/Match/index.sales-amount-sort.test.cjs','frontend/src/pages/Manual/content.json','docs/使用手册.md']
manifest={name:hashlib.sha256((ROOT/name).read_bytes()).hexdigest() for name in files}
(OUT/'delivered-hashes.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2))
parts=[]
for n in files:
 old=OUT/('baseline' if n.startswith('backend/') else 'before')/n
 if old.exists():parts.extend(difflib.unified_diff(old.read_text().splitlines(True),(ROOT/n).read_text().splitlines(True),fromfile='before/'+n,tofile='after/'+n))
(OUT/'task-changes.diff').write_text(''.join(parts))
rows='\n'.join('| '+r['name']+' | 通过 | '+json.dumps(r.get('evidence'),ensure_ascii=False)+' |' for r in browser['checks'])
report=f'''# 清洗任务商品销售额排序 · 验收结果

2026-12-14。本地开发和隔离验收完成；未提交、推送或部署，站内手册尚未上线。未修改正式业务数据。原工作区已有大量改动，本次相对开始时同源快照的差异见[task-changes.diff](../../outputs/sales-amount-sort-20261214/task-changes.diff)。

## 交付行为

在清洗任务的任务复核工作台顶部排序框新增「销售额从高到低」「销售额从低到高」，扩大排序框以显示完整文字。以商品原始sales_amount排序，不补算价格×销量、不使用修正额或显示币种换算结果；0和负值参与，空值始终在末尾。同额按复核ID升序/存档ID降序稳定排序；先整体排序后分页，支持现有搜索和筛选。切换排序回第1页并清空勾选；切换队列沿用既有默认排序行为。

直接影响商品复核所有状态、干扰项共享列表、按筛选批量确认/白牌归类及忽略/排除/恢复查询，兼容旧missing-attrs接口。单条处理仍按当前顺序继续下一条。只清洗品牌和型号视图的独立排序不扩展。按筛选状态处理先去重ID再排序，避免MySQL DISTINCT按未选择金额字段排序限制。权限、金额计算、数据模型、匹配算法、导出发布及worker实现未改。

## 自动化实际结果

| 范围 | 结果 | 证据 |
|---|---|---|
| 本次新增后端用例 | 19项通过，包含极值/空值/同值/11种状态、权限、搜索分页、批次前取数及MySQL方言查询形状 | related-final.xml中的test_match_sales_amount_sort |
| 最终关联专项 | 286通过 | [related-final.log](../../outputs/sales-amount-sort-20261214/related-final.log) |
| 最终原复核/清洗API关联 | 141通过、6失败；6项与改前基线相同，无新增 | [review-clean-final.log](../../outputs/sales-amount-sort-20261214/review-clean-final.log) |
| 前端全量 | 105通过；最后补充手册队列切换说明后，追加手册完整内容、同步检查及新增排序处理器复验通过 | [frontend-all.log](../../outputs/sales-amount-sort-20261214/frontend-all.log)、manual-final.log |
| TypeScript、生产构建 | 通过；仅既有包体大小提示 | typecheck-final.log、build.log |
| 手册三端一致 | content.json已生成Markdown；最新共享源重建后单独复验真实站内显示/搜索及实际下载文件逐字一致 | [downloaded-manual.md](../../outputs/sales-amount-sort-20261214/browser-verified/downloaded-manual.md) |

后端全量（开发期间启动的快照，新增用例当时18项；最终去重补强后的19项及全部直接关联模块已另外复验）：

- 当前：{compare['backend']['currentTerminalSummary']}
- 改前：{compare['backend']['baselineTerminalSummary']}
- 74失败和6错误的标识完全一致，未新增失败或错误。不是全量全绿；未修复这些无关既有问题，未提交。前端基线3项旧失败在当前其他并行工作区改动后消失，不归因于本功能。

失败逐项及原因见[回归失败清单.md](回归失败清单.md)，完整JUnit/错误详情见[test-comparison.json](../../outputs/sales-amount-sort-20261214/test-comparison.json)。最终关联合计427通过、6项基线同名失败，不能表述所有关联功能全通过。

## 真实浏览器与数据验收

使用当前构建、临时SQLite主库和分析库、测试账号、真实后端及权限，无业务响应模拟。9组流程全部通过，页面脚本错误0、服务端5xx为0；{len(data)}项持久化数据核对通过。

| 浏览器用例 | 结果 | 页面/接口证据摘要 |
|---|---|---|
{rows}

SQL核对：原始数据全表不变、已有清洗行及修正值不变；26条忽略后恢复pending、3条筛选确认confirmed，其他任务完整保留；档案原因快照不变，恢复唯一清洗行及匹配结果，负销售额-2.5保留；任务row_filtered为25、row_out与实际一致；无自动发布。

证据：[browser-results.json](../../outputs/sales-amount-sort-20261214/browser-verified/browser-results.json)、[data-results.json](../../outputs/sales-amount-sort-20261214/browser-verified/data-results.json)、[排序截图](../../outputs/sales-amount-sort-20261214/browser-verified/01-amount-desc.png)、[核心页面轨迹](../../outputs/sales-amount-sort-20261214/browser-verified/trace-core.zip)、[最终手册轨迹](../../outputs/sales-amount-sort-20261214/browser-verified/trace-manual.zip)、[受限账号轨迹](../../outputs/sales-amount-sort-20261214/browser-verified/trace-limited.zip)。开发中测试夹具、按钮及输入框定位、队列切换预期修正和一次导航NetworkError记录独立保留。核心8组在同一次新库执行中通过；手册首次核对发现共享源新增周次文字后旧构建与文档不一致，已使用最新源重新构建，在另一隔离浏览器复验B08通过后合并9组结果。原手册失败保留在core-results.json，复验记录在manual-results.json，不将其掩盖为首次全部通过。

## 环境差异、未覆盖及复跑

SQLite代替正式MySQL；旧ISNULL排序仅作等价语法适配，新增金额SQL直接执行。测试账号PBKDF2，关闭外部LLM、翻译、worker、统计预热；迟到响应只延迟真实接口结果，不伪造内容。MySQL方言编译不等同于真实MySQL执行，未覆盖生产锁并发/压力；11状态由pytest覆盖，未逐一点击全部状态页面。导出发布实现未改，本次浏览器验证不自动发布与手册下载，没有新做任务数据导出/发布的端到端流程。只清洗品牌、型号视图及正式部署未做浏览器验收。

[用例与影响范围.md](用例与影响范围.md)列出前置条件、操作、页面/接口/数据预期及不适用项。[README.md](README.md)提供可复跑命令和本地隔离预览入口。最终脚本结束后已关闭临时服务；按README重新启动可交互验收，不使用正式账号。
'''
(ROOT/'docs/sales-amount-sort-acceptance-20261214/验收结果.md').write_text(report)
print('Delivery report written:',len(browser['checks']),'browser flows,',len(data),'SQL checks')
