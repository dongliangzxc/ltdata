# 销量干扰规则本地验收

本次只改本地代码、手册及测试，未提交、未部署，不写正式业务数据。原工作区已有大量改动，全部保留；本次相对开始时的文件差异保存在 `outputs/sales-filter-20261214/*diff`。

## 重跑

需要现有 `backend/.venv`、`frontend/node_modules`、Playwright和Google Chrome。当前系统的应用内Node不能加载Rollup本机模块，构建使用缓存运行时Node；无须删除或重装项目依赖。

```sh
python3 docs/sales-filter-acceptance-20261214/run-tests.py --related
python3 docs/sales-filter-acceptance-20261214/run-tests.py
node docs/sales-filter-acceptance-20261214/run-frontend.cjs
node frontend/scripts/sync-manual.mjs --check
cd frontend
node node_modules/typescript/bin/tsc --noEmit
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/vite/bin/vite.js build --outDir ../outputs/sales-filter-20261214/dist
```

在项目根目录启动隔离服务（常驻进程，另开终端跑浏览器）：

```sh
backend/.venv/bin/python docs/sales-filter-acceptance-20261214/server.py
node docs/sales-filter-acceptance-20261214/browser.cjs
backend/.venv/bin/python docs/sales-filter-acceptance-20261214/check-data.py
```

服务每次启动创建全新临时数据库和目录，并将临时入口及PID写入 `outputs/sales-filter-20261214/environment.json`。浏览器脚本每次从新服务初始状态开始；不要对同一已执行过的临时库重复运行全流程。临时账号为 `sales_admin` / `sales_limited` / `sales_denied`，密码均为 `LocalAudit123!`，只用于此临时环境。

复验时可为服务、浏览器及数据检查三个命令设置相同的绝对路径 `QA_OUTPUT_DIR`，保存独立证据，避免覆盖上一轮结果。先将当前前端构建至该目录的 `dist`，再启动服务。例如本次复验目录为 `outputs/sales-config-recheck-20261214`；后端日志、前端测试结果和类型检查/构建日志也独立保存在该目录。

## 覆盖与限制

- 浏览器实际操作当前构建页面和真实API，未模拟业务接口；10组流程、32项SQL/文件核对及截图和轨迹见输出目录。
- 独立SQLite主库/分析库与正式MySQL不同；账号哈希改用PBKDF2，关闭统计预热、外部翻译、LLM及后台worker。重新处理执行真实同步业务流程；后台/增量路径由自动化覆盖。未覆盖MySQL并发压力、正式数据写入、上线及所有旧规则表单组合的浏览器穷举。
- 属性与价格按既有“重新处理”机制重新计算；本次确认原始数据、人工确认/忽略/排除状态和备注保留，不承诺未关联当前属性规则的旧计算属性逐字保留。
- 规则沿用按品类、跨平台/月份、首条命中机制。单次恢复不自动改规则；再次主动应用规则仍会过滤。
- 完整回归包含既有失败，不允许将结果表述为全量通过，详见验收报告和机器可读失败清单。未全绿不得提交。

新版复跑脚本自动创建输出目录；普通专项/全量运行不依赖首次开发的baseline目录。`--baseline`仅供已准备基线快照时使用；精确正式基线与候选比较请使用sales-config-release-20261215目录的流程。
