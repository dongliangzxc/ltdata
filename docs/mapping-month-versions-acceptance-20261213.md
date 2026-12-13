> 本文保留开发与隔离验收阶段记录；用户随后明确授权上线，实际部署与生产验收见[发布记录](../mapping-month-versions-release-20261213.md)，以最终发布JSON为准。

# 映射按月份保留与无月份兜底 · 2026-12-13

本地实现与隔离验收完成，**未上线、未提交、未推送**，未迁移或修改正式业务数据。开发与完整回归基底已更新到最新远端`e2476ec1e969cfa78500384dcc29f62ecf327a92`，保留新合入的分发月度对比、干扰项排序/销量/布局及手册内容；不是以旧32cbb66覆盖其他发布。独立工作树：/Users/linli04/.codex/worktrees/mapping-undated-fallback/luotu。

同一平台＋商品ID＋确认年月独立保存。先处理9月，再补6月，顺序不覆盖已有月份；同月重传只更新该月，人工启停也按版本保留。不同年份分开，无月份版本单独保存，另一月新建默认自动。导入、旧式型号库导入、单条/批量人工确认、任务恢复及复核详情均已调整。

默认按各条数据实际月份使用上一个自然月。无月份兜底采用向用户说明的逐链接建议：同平台和商品ID不存在上月版本时用无月份版；有上月版时不自动兜底，包括上月版被人工禁用。其他商品/平台不互相抑制。不自动用更早有月份版本补缺。人工启用仍优先；同时多个版本可用时优先上月、无月份、最新其他人工启用月份，每个URL只选一条。缺失业务月份不猜当前月。

手工编辑年月属于移动当前版本，目标月已存在则409并保留双方；保留两个年月应新增或导入。p92以生成年月键替换旧唯一约束，空月份也不能重复，原数据和人工状态保留；同链接已有多个版本时拒绝降级，避免删历史。**过去已被覆盖的月份无法自动恢复，需要重新导入源文件。**

## 最终集成验证

| 检查 | 实际结果 |
|---|---|
| 完整后端 | 基底2303项，候选2326项；新增23项通过，2239通过（含意外通过）、73既有失败、6既有错误、8跳过（含预期失败）。失败名称与消息逐项同基底、新增失败0，不是全绿。[对比](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/test-comparison.json) |
| 本次及关联专项 | 从最新完整候选结果提取的155项全部通过，含版本、导入、批量/单条确认、缓存/批次、权限、型号库及迁移保护。[JUnit](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/special.xml) |
| 前端/类型/构建 | 91个测试文件通过，类型检查和当前生产构建通过。[逐文件](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/frontend/frontend-results.json)、[构建与浏览器日志](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/browser-final.log) |
| 真实浏览器 | 最新集成代码12组通过：原月/周/混合月任务、跨页启停、权限、创建编辑、同月/跨月导入、9月→6月→9月、兜底/禁用/人工/恢复/删除、混合月一键确认、手册真实下载及1024布局。异常/500为0。[逐项](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/isolated-final/browser-results.json)、[轨迹](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/isolated-final/trace.zip) |
| 独立SQL | 页面操作后以及真实worker操作后，均核对7组：各月份实际保存型号/人工状态、任务结果和仅删除临时记录。[核对](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/isolated-final/data-verification.json) |
| 独立worker | 同一个实际worker常驻进程执行9轮：9月→6月→9月，外部会话增删上月版本及切换人工/自动；缓存开启仍即时生效。[结果](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/isolated-final/worker-results.json)、[日志](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/isolated-final/worker.log) |
| 手册 | 共享源、生成文档同步，当前构建搜索和下载通过；下载与生成Markdown逐字节相同。标题为“优先使用上一个月链接，无月份按需兜底”。[实际下载](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/isolated-final/downloaded-manual.md) |
| 迁移 | SQLite真实p91→p92、旧行保留、多月后拒绝降级、清理仅测试新增版后隔离降级/重升；MySQL DDL、生成列唯一键/顺序及upsert离线验证。未做真实MySQL迁移。 |
| 源码 | 当前98个Python模块逐项与完整候选快照哈希一致。[指纹](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/candidate-app-manifest.json) |

先在32cbb66完成一轮验收，随后发现其他远端发布，合入最新e2476ec后完整复验；早期证据保留在上级目录，最终以本integrated-e2476ec为准。第一次扩展批量样例误将候选评分填为0.9，接口使用整数90，曾产生测试接口500；已修正fixture并完整复跑，未修改业务评分规则，最初失败日志保留在上级isolated。

## 未覆盖与环境差异

测试全部使用独立SQLite、临时目录及账号，密码PBKDF2，关闭LLM/翻译/统计预热；页面阶段真实后台匹配线程、额外独立真实worker，无模拟业务接口。本机无MySQL/Docker，**未执行实际MySQL迁移、MySQL锁竞争、正式镜像演练、百万行压力、多用户并发写或正式业务写入**。不能把SQLite结果等同这些场景通过，上线前仍需独立MySQL和实际API/worker镜像演练；不可直接复用只迁移p91的旧发布脚本。

本次新增关联检查覆盖完整现有后端（含新分发及干扰项用例）和全部前端测试；新分发/干扰项完整页面验收证据由各自已有验收记录提供，本次未重跑其所有页面写入流程，不表述为所有关联功能全绿。单模块品类读取403、失败任务直接匹配409未纳入修复，浏览器实际检查权限边界并使用允许的重新处理入口。

[用例与影响范围](/Users/linli04/.codex/worktrees/mapping-undated-fallback/luotu/docs/mapping-month-versions-acceptance-20261213/用例与影响范围.md)、[复跑入口](/Users/linli04/.codex/worktrees/mapping-undated-fallback/luotu/docs/mapping-month-versions-acceptance-20261213/README.md)、[摘要](/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-20261213/integrated-e2476ec/acceptance-summary.json)。
