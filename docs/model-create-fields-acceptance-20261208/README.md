# 新建型号字段回归验收

详细影响范围、前置/步骤/预期及未覆盖项见[验收报告](../model-create-fields-20261208.md)。结果：15组真实隔离浏览器、67个前端测试文件/类型/构建通过。后端全量1745通过，既有80失败/6错误逐项一致，无新增；修复已于2026-12-08以f29ec1a上线，正式8组检查通过，详见../model-create-fields-release-20261208.md。

从仓库根目录运行。先用本机Node执行`frontend/scripts/sync-manual.mjs`，在frontend目录执行TypeScript类型检查及Vite构建。当前环境Node位于`/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node`；browser.cjs中的Playwright/Chrome路径可按本机安装调整。

1. `backend/.venv/bin/python docs/model-create-fields-acceptance-20261208/server.py`：建立全新临时SQLite主/分析库，创建临时账号及样本，启动8068端口；QA_PORT可调整。数据库和文件均在系统临时目录，不连接正式RDS，不读取Go密钥，关闭模型服务。
2. 使用上述Node运行`docs/model-create-fields-acceptance-20261208/browser.cjs`：真实登录、点击、输入、创建、查询、权限和下载；产生截图/trace/逐项结果。只有独立样本会被修改。RESUME_FROM用于脚本排查续跑，完整验收应启动全新的server并从01重跑。
3. `backend/.venv/bin/python docs/model-create-fields-acceptance-20261208/db-snapshot.py`：读取此脚本目录environment.json所指向的临时库，只读核对；预期变更见data-verification.json。server启动时保存data-before.json，验收后保存该命令输出为data-after.json。

本目录保存可复跑源和小型结果；首次重新运行会更新同名结果。data-verification.json中的deployed=false为原隔离验收阶段记录；当前上线状态见发布报告。原始日志、前后快照、下载手册、截图与trace保留在本机`outputs/model-create-fields-20261208/`。不得将正式账号/密钥或业务数据库配置用于这些脚本。执行完后停止该临时server进程，不影响正式服务。临时账号PBKDF2、SQLite差异及权限fixture修正详见报告。


## 正式只读验收

production-browser.cjs在用户授权发布后使用现有服务器账号的临时令牌检查正式页面，阻止全部非GET业务API请求，不开启正式trace/HAR，不写令牌到文件。只在已有发布授权和服务器权限下运行。先通过SSH在现有API容器执行production-state.py，将只读清单保存到outputs/model-create-fields-release-20261208/production-before.json，再用本机Node运行production-browser.cjs。QA_RELEASE_DIR可指定独立证据目录。正式型号创建/字段变更不在该脚本范围，正例和异常写入由前述隔离15组覆盖；没有合适正式样本或账号的步骤明确记录not-covered。
