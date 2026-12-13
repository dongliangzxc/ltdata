"""Render final acceptance status from machine-readable execution evidence."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CODE = Path(__file__).resolve().parent
OUT = ROOT/'outputs/overseas-fuzzy-20261213'
comparison = json.loads((OUT/'test-comparison.json').read_text())
report = json.loads((OUT/'browser-results.json').read_text())
assert not report.get('failure') and not report['pageErrors'] and not report['serverErrors']
comparison_line = f"候选全量的 {comparison['candidate_failures_and_errors']} 项失败/错误中，{comparison['reproduced_in_baseline']} 项在撤销本次四处业务改动的基线中复现；未复现 {len(comparison['not_reproduced'])} 项。初次基线额外失败 {len(comparison['baseline_only'])} 项，均因基线副本漏带sql/init.sql；补齐该测试文件后2项单独复跑通过，见baseline-support.xml。80项候选失败的错误信息与基线完全一致。"
rows = '\n'.join(f"| {case['name']} | 通过 |" for case in report['checks'])
text = f'''# 海外原始数据价格、销额模糊匹配验收结果（2026-12-13）

## 交付结论

本地实现完成，**未提交、未部署；正式站内手册未上线**。影响后续虾皮、亚马逊原始数据上传及海外清洗补充数据，不改写已有模板、历史金额或缺失值。用户提供的是截图，因此未用完整原始业务文件验收；已构造同类 ₫ 表头及更广泛多国单位/前后缀文件。

- 表头含“价格”匹配价格，含“销售额”或“销额”匹配销售额；不限制单位的括号、位置或写法。同列同时命中时销额优先；多个候选继续人工确认，避免任取一个数值。
- 前后端自动推荐、单文件重选模板、批量上传采用相同规则；同步修正亚马逊完整表头定位和海外补充数据模板适配，其他平台及其他导入模块规则保持。
- 金额单元格不自动去单位、不换汇、不按价格×销量补算。0、0.01、原币小数及商品ID前导零保持。

## 实际执行结果

| 验证范围 | 实际结果 |
|---|---|
| 新增后端回归 | **30通过**；撤销本次改动后29失败、1通过，证明能复现旧匹配问题 |
| 本次及关联后端235项 | 228通过、6预期失败、1失败（strict XPASS：忽略必填源列用例已通过但旧标记仍声明应失败）；基线单独复现该标记失败 |
| 后端全量2330项 | 2241通过、74失败、6设置错误、1跳过、6预期失败、2非严格XPASS；**全量未通过** |
| 前端全部92个测试文件 | 89通过、3失败；3项均在撤销本次前端匹配改动的基线复现 |
| 类型检查及生产构建 | 通过；构建只有原有大资源包提示 |
| 真实浏览器 | **{len(report['checks'])}组通过**；无页面脚本异常、无业务接口5xx |
| SQL/API/下载独立核对 | 12条来源记录、11个上传任务、2条实际导出记录一致；补充上传快照及重复回滚正确 |
| 操作手册 | JSON共享源、生成文档、隔离站内显示/搜索、实际下载一致；独立快手指南同步检查也通过 |
| 源码与构建 | 192个文件哈希与验收时一致，见source-build-manifest.json |

{comparison_line}

全量失败集中在旧测试鉴权预期、bcrypt环境、SQLite迁移品牌表、既有品类/历史匹配断言和strict xfail标记；没有把这些失败归为通过，也没有改动其他在途功能。前端失败文件为 DataPeriodFilter.test.cjs、PlatformStats/index.system-filtered.test.cjs、Upload/index.weekly.test.cjs，分别为周次选项预期、测试模块加载桩、周度文案断言；当前与基线均复现。逐用例错误、栈和对照见JUnit与JSON。

## 浏览器逐组结果

| 实际操作 | 结果 |
|---|---|
{rows}

额外实际请求覆盖受限账号上传表头、质量验证、确认入库及模板新增/修改/删除均403，匿名401；越权后模板和来源总数不变。其他真实页面流程包括国内五平台批量、海外分发、清洗快照、原始数据搜索、Excel下载、手册搜索下载、1024视口；范围对应[用例与影响范围](用例与影响范围.md)。

## 环境差异与未覆盖

使用当前前端构建、真实FastAPI应用、独立SQLite主库/分析库、临时文件目录和测试账号。SQLite进度元数据与导入同事务写入；测试账号使用pbkdf2_sha256，关闭统计预热、后台清洗worker、翻译及LLM外部调用；真实增量清洗使用既有同步兼容分支。没有业务接口mock。

未覆盖正式MySQL并发写锁、线上部署、线上手册、正式业务全量文件及历史漏金额回填；没有生产环境写入。新逻辑为同步字段归一化，不涉及响应版本或新状态机；并发任务既有自动化结果按全量实际结果记录，不将SQLite浏览器验收等同生产并发验收。浏览器补充数据实际调用虾皮接口；亚马逊自动/显式补充映射由后端矩阵验证，未单独操作其补充页面。其他平台TK未启用本次模糊规则，沿用专用FastMoss字段规则，相关自动化纳入全量。

最初直接全量pytest在收集阶段连接本机MySQL失败，随后使用run-tests.py显式独立数据库完整执行；最初新增测试导入路径问题已修正，最终30项全部通过。上述历史执行也保留日志。

## 证据与复跑

[复跑说明](README.md)。以下均为本地隔离证据：

- [浏览器结果](../../outputs/overseas-fuzzy-20261213/browser-results.json)、[Playwright轨迹](../../outputs/overseas-fuzzy-20261213/trace.zip)、[映射页面截图](../../outputs/overseas-fuzzy-20261213/02-single-mapping.png)、[单文件确认截图](../../outputs/overseas-fuzzy-20261213/12-single-fuzzy.png)。
- [数据独立核对](../../outputs/overseas-fuzzy-20261213/data-evidence.json)、[实际原始数据导出](../../outputs/overseas-fuzzy-20261213/rawdata-overseas.xlsx)、[实际下载手册](../../outputs/overseas-fuzzy-20261213/downloaded-manual.md)。
- [新增回归](../../outputs/overseas-fuzzy-20261213/regression-after.xml)、[改动前回归](../../outputs/overseas-fuzzy-20261213/regression-before.xml)、[关联回归日志](../../outputs/overseas-fuzzy-20261213/related-tests.log)。
- [后端全量](../../outputs/overseas-fuzzy-20261213/backend-full.xml)、[基线全量](../../outputs/overseas-fuzzy-20261213/baseline-full.xml)、[前端全部结果](../../outputs/overseas-fuzzy-20261213/frontend-results.json)、[逐项基线对照](../../outputs/overseas-fuzzy-20261213/test-comparison.json)。
'''
(CODE/'验收结果.md').write_text(text)
print(CODE/'验收结果.md')
