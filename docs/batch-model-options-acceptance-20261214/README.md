# 一键确认型号完整性验收（2026-12-14）

修复任务485反馈的“小天才 待补”不在一键确认选项中。前端一键确认和失效型号重新指定共享现有的全量分页加载、品类缓存、排序及搜索索引；不修改后台确认、型号数据、权限或映射规则。

复跑：

```sh
backend/.venv/bin/python docs/batch-model-options-acceptance-20261214/rerun.py
backend/.venv/bin/python docs/batch-model-options-acceptance-20261214/run-frontend.py
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend outputs/batch-model-options-20261214/backend-full.xml
```

第一条执行类型检查、当前源码生产构建、真实FastAPI/独立SQLite数据库和临时目录/临时账号、9组本次Playwright用例及17组关联浏览器回归、SQL核对；浏览器脚本不模拟业务成功数据。B05把受限账号真实GET /api/users产生的403响应转发给第二页请求，用于注入加载失败；B06只延迟真实接口响应。QA_SOURCE_ROOT/QA_OUTPUT_DIR/QA_PORT/QA_NODE/QA_PLAYWRIGHT/QA_CHROME可覆盖，默认8114端口。QA_REUSE_BUILD=1仅适用于源码和构建未变时。复跑会创建新的临时数据库；不连接正式库。

生产只读复现脚本 `production-readonly.cjs` 使用现有管理员短时token（仅内存）、拦截所有业务写请求，不保存正式token、trace、HAR。需要已有服务器SSH访问；它断言旧版前50条缺失现象，修复上线后该断言预计失效。它不部署、不提交、不修改正式数据。

隔离环境差异：SQLite代替MySQL；关闭LLM、翻译、后台清洗和统计预热；测试账号使用PBKDF2。数据库、截图、轨迹、下载手册、测试日志位于 `outputs/batch-model-options-20261214/`。真实发布导出、大数据压力、多用户并发及MySQL并发不在本次浏览器覆盖中。

详情见[测试用例](测试用例.md)及[验收结果](验收结果.md)。全量失败时脚本保留所有结果；不把局部通过视为全量通过。不提交、不推送、不部署；原工作区已有在途变更保持原样。

本目录的验收结果是开发工作区历史记录；用户随后授权上线，精确发布候选另按[发布说明](../batch-model-options-release-20261214/README.md)重新验证，最终状态以主工作区发布记录为准。
