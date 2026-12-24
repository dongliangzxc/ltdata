# 复跑导出历史验收

> 此处是开发工作区验收记录，数字和未发布状态为首次验收时的结果。正式基线、发布候选和部署验证请参阅[独立发布记录](../export-history-release-20261224/README.md)。

在项目根目录执行。使用项目 backend/.venv、frontend/node_modules、本机 Chrome 和 Playwright。登录、主库、分析库、上传目录和导出目录均为临时测试用途。不会在正式环境创建或下载文件。

```sh
D=docs/export-history-20261224
O="$PWD/outputs/export-history-20261224"
mkdir -p "$O"
node frontend/scripts/sync-manual.mjs --check
bash "$D/frontend.sh" > "$O/frontend.log" 2>&1
backend/.venv/bin/python "$D/run-tests.py" > "$O/backend.log" 2>&1
bash "$D/focused.sh" > "$O/compatible.log" 2>&1
backend/.venv/bin/python "$D/rerun.py"
backend/.venv/bin/python "$D/compare.py"
```

- 后端 run-tests.py 默认跑全部 pytest 并生成 JUnit，可传入相对 backend 的测试路径。baseline/ 保存本次动工前启动的同环境全量结果，compare.py 比较同名用例。前端脚本逐个执行所有 .test.cjs，失败继续并以非零状态退出。单跑用例可执行 `node frontend/src/pages/Export/index.history.test.cjs`。
- focused.sh 通过 PYTHONPATH 仅在复跑进程使用本机缓存的 bcrypt 4.0.1，未修改正式依赖或项目虚拟环境。如缓存位置不同，QA_BCRYPT4 指向该版本包所在目录。
- rerun.py 可单独传入 build、history、completion 或 dispatch。build 执行 TypeScript 和 Vite，后面三组使用同一构建。history 在 8365 启动真实应用，复用成品完成条件隔离服务，seed.py 仅调整该服务临时数据库，browser.cjs 操作页面后由 check.py 读库、逐字节核对下载件和解析工作簿。completion 在 8366 复用 20261213 成品完成条件验收。dispatch 在 8367 复用 20261210 分发权限验收，仅调整证据和构建路径。各组结束后自动关闭服务。输出目录保存测试账号的轨迹、页面和日志，仅限本地验收使用。
- 本机手动体验可在构建后从根目录运行下方命令。地址为 [隔离数据导出](http://127.0.0.1:8365/export)。测试账号 audit_admin、audit_limited 的临时密码在既有隔离 server.py 中。该入口提供原始成品验收数据，登录后可从 [任务 8](http://127.0.0.1:8365/match?job_id=8) 导出，再到导出历史刷新并切换账号下载。按 Ctrl+C 退出。截图中的多月份和年周样本由 history 自动验收准备。

```sh
QA_DIST="$PWD/outputs/export-history-20261224/dist" \
QA_OUTPUT_DIR="$PWD/outputs/export-history-20261224/preview" \
QA_PORT=8365 backend/.venv/bin/python docs/export-completion-acceptance-20261213/server.py
```

## 数据库和兼容性

新增 export_downloads 表，按成品导出任务与账号唯一记录首次领取时间、姓名和用户名。新文件使用 export_jobs 原有字段保存生成时范围。迁移 export_downloads_20261224 依赖当前工作区 sales_coeff_14_4，兼容应用 create_all 已建立新表的情况。降级会移除下载人表，正式回退前需备份。历史文件不补造下载人。上线时前后端需配套，旧页面直接打开文件链接无法携带登录身份，请刷新页面后重新下载。当前没有部署。
