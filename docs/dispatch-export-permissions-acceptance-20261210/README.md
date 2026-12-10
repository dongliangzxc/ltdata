# 分发结果下载人员与品类权限验收

日期：2026-12-10。功能仅在本地实现，未部署；测试不使用正式账号、数据库或文件。

使用方式：管理员进入「用户管理」→ 新增/编辑人员 → 勾选「数据管理」→ 在「分发结果下载品类」选择品类并保存。普通账号下载范围与通用品类权限取交集；下载品类留空即拒绝，管理员全部允许。保存后后端立即生效，刷新页面更新Tab。

入口与记录：

- [用例与影响范围](./用例与影响范围.md)
- [验收结果](./验收结果.md)
- [全量失败逐项对照](./全量失败对照.md)
- 原始证据目录：`outputs/dispatch-export-permissions-20261210/`，含浏览器轨迹、截图、4个Excel样本、实际下载手册、逐项结果、数据库核对及自动化日志。

在项目根目录复跑（本机没有npm命令，使用已有Node与Vite入口；构建时使用非应用沙箱Node，避免macOS原生Rollup模块签名限制）：

```sh
node frontend/scripts/sync-manual.mjs --check
(cd frontend && node node_modules/typescript/bin/tsc --noEmit)
(cd frontend && /Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/vite/bin/vite.js build --outDir ../outputs/dispatch-export-permissions-20261210/frontend-dist)
(cd frontend && for f in $(find src -name '*.test.cjs'); do node "$f" || exit 1; done)
backend/.venv/bin/python docs/dispatch-export-permissions-acceptance-20261210/run-tests.py
backend/.venv/bin/python docs/dispatch-export-permissions-acceptance-20261210/auth-smoke.py
```

页面验收先在一个终端启动隔离服务（每次启动创建全新SQLite数据库和文件目录）：

```sh
backend/.venv/bin/python docs/dispatch-export-permissions-acceptance-20261210/server.py
```

另一个终端执行真实页面、接口、文件与数据核对：

```sh
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node docs/dispatch-export-permissions-acceptance-20261210/browser.cjs
backend/.venv/bin/python docs/dispatch-export-permissions-acceptance-20261210/check-data.py
backend/.venv/bin/python docs/dispatch-export-permissions-acceptance-20261210/compare-results.py
```

本地验收入口：`http://127.0.0.1:8093/login`。测试管理员`grant_admin`、下载人员`grant_reader`、未授权人员`grant_denied`，测试专用密码见server.py；禁止用于正式账号。

环境差异：正式环境MySQL，本验收用SQLite；测试进程使用PBKDF2密码哈希；工作台`/app/exports`容器路径映射到独立临时目录；关闭统计预热、后台清洗、翻译和LLM。导出线程、业务接口与页面均真实执行。全量原始测试仍保留默认密码库配置，其已有bcrypt兼容错误另由auth-smoke.py及真实登录验收补充验证，不能据此宣称原始全量通过。

上线需先在独立MySQL测试库验证迁移，再按项目流程提交、推送、部署并执行`alembic upgrade head`。本次新增迁移`p87a1b2c3d4e5`不给存量普通用户自动授权；迁移前的应用不能直接使用新字段。未进行提交或部署。
