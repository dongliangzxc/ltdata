# 清洗任务商品销售额排序 · 本地验收

任务复核工作台排序框新增「销售额从高到低」「销售额从低到高」，对筛选结果整体排序后分页；原始sales_amount口径、空值置后、同额ID稳定排序。已同步商品队列、干扰项共享列表、批量确认和批量状态处理的查询类型与后端分支。手册已本地更新，未提交或部署。

本工作区已有大量其他改动；保留原工作区，以开始时同源副本比较，不以Git HEAD覆盖。用例与依赖范围见[用例与影响范围.md](用例与影响范围.md)，结果见[验收结果.md](验收结果.md)，既有失败详情见[回归失败清单.md](回归失败清单.md)。

复跑需要现有backend/.venv、frontend/node_modules、本机Google Chrome和缓存Playwright。应用内Node加载Rollup受macOS签名限制，构建使用缓存Node；不删除或重装业务依赖。

```sh
# 项目根目录；独立终端启动本地预览时也可只运行server.py
node frontend/scripts/sync-manual.mjs --check
node docs/sales-amount-sort-acceptance-20261214/run-frontend.cjs
(cd frontend && /Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/typescript/bin/tsc --noEmit && /Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/vite/bin/vite.js build --outDir ../outputs/sales-amount-sort-20261214/dist)
QA_TEST_SELECTION='tests/test_match_sales_amount_sort.py tests/test_filtered_items_sort.py tests/test_batch_review_confirm.py tests/test_match_bulk_correction.py tests/test_filtered_actions.py tests/test_filtered_recovery.py tests/test_match_search_counts.py tests/test_review_multi_search.py tests/test_match_series_filter.py tests/test_match_api.py tests/test_clean_api.py' backend/.venv/bin/python docs/interference-ui-acceptance-20261212/run-full-tests.py backend "$PWD/outputs/sales-amount-sort-20261214/related-replay.xml"
backend/.venv/bin/python docs/interference-ui-acceptance-20261212/run-full-tests.py backend "$PWD/outputs/sales-amount-sort-20261214/all-replay.xml"
# 每次生成全新数据库并执行真实页面、真实接口和SQL核对，结束后关闭临时服务。
QA_OUTPUT_DIR="$PWD/outputs/sales-amount-sort-20261214/browser-replay" backend/.venv/bin/python docs/sales-amount-sort-acceptance-20261214/run-browser.py
```

只运行可交互预览：从根目录运行`backend/.venv/bin/python docs/sales-amount-sort-acceptance-20261214/server.py`，然后查看outputs/sales-amount-sort-20261214/environment.json的url，在该地址登录amount_admin / LocalAudit123!，进入`/match?job_id=1`；账号和密码仅用于新建临时库。脚本不使用正式数据或正式账号。结束后Ctrl+C关闭。重跑浏览器全流程需新建服务，不能重复使用已处理过的测试库。

本次最终浏览器证据保存于outputs/sales-amount-sort-20261214/browser-verified：browser-results.json、data-results.json、截图、trace-core.zip/trace-limited.zip/trace-manual.zip、downloaded-manual.md、环境和数据快照。核心8组与最终手册复验1组汇总为9组；core-results.json保留旧构建手册不一致的首次失败，manual-results.json为最新共享源重建后的通过证据。执行脚本在本docs目录，可复跑；完整自动化日志/JUnit、前端结果和test-comparison.json保存在outputs/sales-amount-sort-20261214。

环境差异：SQLite主库/分析库代替正式MySQL；只对已有ISNULL()排序使用等价语法适配，新增sales_amount排序直接执行原SQL。临时账号PBKDF2哈希，关闭外部LLM、翻译、后台worker和统计预热。MySQL方言编译检查不是MySQL实际执行，不证明锁竞争/压力或生产部署成功。

本次因共享工作区手册更新，最后单独复验手册的命令如下（普通全流程仍用上方命令）：

```sh
QA_CASES=B08 QA_OUTPUT_DIR="$PWD/outputs/sales-amount-sort-20261214/browser-manual" backend/.venv/bin/python docs/sales-amount-sort-acceptance-20261214/run-browser.py
backend/.venv/bin/python docs/sales-amount-sort-acceptance-20261214/combine-evidence.py
backend/.venv/bin/python docs/sales-amount-sort-acceptance-20261214/render-report.py
```
