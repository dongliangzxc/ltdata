# 新建品牌、型号弹窗字段顺序（2026-12-14）

本目录保留开发阶段记录。2026-12-15用户已要求上线，实际发布门禁与正式结果见[发布说明](../create-model-layout-release-20261215/README.md)。

[完整用例与影响范围](测试用例.md) · [实际验收结果](验收结果.md)

本次仅调整共用新建型号弹窗的布局，产品系列沿用品类配置。手册同步到共享JSON与生成文档，并实际验证站内搜索、显示和下载。未提交、推送或部署。

## 在当前源码复跑

仓库根目录执行：

```sh
node frontend/scripts/sync-manual.mjs --check
backend/.venv/bin/python docs/create-model-layout-acceptance-20261214/run-tests.py
backend/.venv/bin/python docs/create-model-layout-acceptance-20261214/rerun.py
```

第一条检查手册一致性；第二条执行前端全部测试及14个关联后端测试文件，逐项保留失败并返回非零；第三条执行类型检查、生产构建、真实后端/临时数据库/Playwright 24组操作和SQL核对，最后停止服务。不能用浏览器通过代替自动化全绿。

默认证据目录为`outputs/create-model-layout-20261214/`，端口8124；占用则拒绝运行。QA_NODE指定Node，QA_PORT换端口，QA_OUTPUT_DIR指定证据目录，QA_SOURCE_ROOT指定固定源码。QA_PLAYWRIGHT/QA_CHROME可覆盖本机Playwright模块和Chrome路径。QA_USE_EXISTING_BUILD=1仅在同源码已有OUT/dist时使用。QA_CASE_FROM与QA_SKIP_DATA_CHECK仅用于脚本专项调试，完整验收不得设置。

## 本次最终证据

工作区存在其他任务并行改动，已固定源码，避免混合版本作为最终结论：

- `outputs/create-model-layout-20261214/verified-source/`：当前源码快照；同级`verified-source-manifest.json`记录全部文件哈希。本次弹窗、测试及型号相关手册章节与当前工作区一致。
- `.../verified/`：类型检查、生产构建、后端374用例及失败基线对照；前端最终结果以`frontend-final.json/.log`为准，首次快照漏复制同步脚本导致的手册环境失败已补齐后复跑消除。
- `.../browser-final/`：最终24组同一临时数据库操作、SQL、手册下载、截图与每账号trace，端口8126。使用verified/dist相同构建，不混合不同数据库的通过结果。
- `.../manual-final/`：其他任务后续修改上传/复核章节后，基于已验收前端仅替换最新手册JSON，重新类型检查、构建并补跑手册搜索/下载1组；手册源在manual-source，哈希见manual-source-manifest.json。
- 根目录的首轮工作区结果、verified中的早期浏览器结果、browser-attempt3和layout-smoke是排查过程，不作为最终完成依据。排查包括Chrome启动挂起、按钮图标/嵌套重名字段导致的脚本定位问题和品牌接口正确的201断言；最终脚本已修正，业务代码未因此变更。

复跑固定快照对应的完整验收：

```sh
QA_SOURCE_ROOT="$PWD/outputs/create-model-layout-20261214/verified-source" QA_OUTPUT_DIR="$PWD/outputs/create-model-layout-20261214/verified" backend/.venv/bin/python docs/create-model-layout-acceptance-20261214/run-tests.py
QA_PORT=8126 QA_SOURCE_ROOT="$PWD/outputs/create-model-layout-20261214/verified-source" QA_OUTPUT_DIR="$PWD/outputs/create-model-layout-20261214/browser-final" backend/.venv/bin/python docs/create-model-layout-acceptance-20261214/rerun.py
```

上述命令会覆盖相应运行结果，复跑时可更换QA_OUTPUT_DIR保存旧证据。需要重新固定最新源码时，运行`prepare-snapshot.py`；目标已存在会拒绝覆盖，先选择新的QA_OUTPUT_DIR。`compare-baseline.py`在相同后端源码、改动前弹窗下复跑失败用例，并断言新布局回归在旧弹窗失败；使用本次保存的`CreateModelModal.before.tsx`作前置资料。`write-report.py`从最终证据生成报告。

SQLite代替正式MySQL；关闭外部LLM/翻译、后台清洗及统计预热，账号使用临时PBKDF2密码。数据和文件目录独立；不读取正式数据库或凭据。MySQL并发、压力、其他浏览器和正式平台写入未覆盖。数据库路径保存在各轮environment.json，供只读核查。

## 查看本地页面

启动独立预览（新建临时测试资料，不覆盖最终证据，Ctrl+C停止）：

```sh
QA_PORT=8124 QA_BACKEND_ROOT="$PWD/outputs/create-model-layout-20261214/verified-source/backend" QA_DIST="$PWD/outputs/create-model-layout-20261214/manual-final/dist" QA_OUTPUT_DIR="$PWD/outputs/create-model-layout-20261214/preview" backend/.venv/bin/python docs/create-model-layout-acceptance-20261214/server.py
```

打开[本地预览](http://127.0.0.1:8124)，临时账号`audit_admin`、密码`LocalAudit123!`，进入产品属性管理→新增型号；任务编号见preview/environment.json。该密码仅用于独立本地测试库。
