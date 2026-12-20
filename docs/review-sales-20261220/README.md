# 任务复核销量验收

在仓库根目录使用已有 Python 虚拟环境、Node 20、前端依赖、Playwright 和 Google Chrome。仅本机测试，需允许监听 127.0.0.1。选取一个新的输出目录保留先前证据。

```sh
export QA_NODE="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node"
export QA_OUTPUT_DIR="$PWD/outputs/review-sales-20261220/recheck-$(date +%Y%m%d-%H%M%S)"
export QA_DIST="$QA_OUTPUT_DIR/dist"
mkdir -p "$QA_OUTPUT_DIR"
D=docs/review-sales-20261220
P=backend/.venv/bin/python
"$QA_NODE" frontend/scripts/sync-manual.mjs --check
(cd frontend && "$QA_NODE" node_modules/typescript/bin/tsc --noEmit && "$QA_NODE" node_modules/vite/bin/vite.js build --outDir "$QA_DIST")
"$P" "$D/run-tests.py" --frontend > "$QA_OUTPUT_DIR/frontend-run.log" 2>&1
"$P" "$D/run-tests.py" > "$QA_OUTPUT_DIR/backend-tests.log" 2>&1
"$P" "$D/browser.py"
"$P" "$D/browser.py" --related
"$P" "$D/position.py"
```

后端按关联文件运行，测试失败会返回非零，请查看 backend-tests.log 和 backend-tests.xml。重跑前端测试时每个脚本独立执行。此次改前对照为开发开始时的工作区副本，包含当时尚未提交的改动，可用 QA_SOURCE_ROOT 指向原证据目录的 before 并指定新的 QA_OUTPUT_DIR。

浏览器脚本复用 sales-amount-sort-acceptance-20261214 的隔离服务与样本，每轮独立创建临时库和文件目录，完成后关闭服务。默认执行本次用例，--related 执行现有销售额排序及上下游用例。position 复用既有连续定位验收，其 P16 按现行规则检查未完成任务禁止导出，再从已完成的单条任务实际下载。临时测试账号和数据仅用于本地，测试轨迹请保留在本机。可从数据目录 environment.json 查看运行时目录。脚本不对正式平台执行操作。

[用例和影响范围](测试用例.md) · [执行结果](验收结果.md)

全部执行结束后运行 `"$P" "$D/verify.py"`，对比同一批后端用例及改前基线，核对三个浏览器流程的构建文件、下载手册、异常和轨迹包。默认使用首次验收的 baseline-expanded 目录，可将 QA_BASELINE 指向含改前 backend-tests.xml 的其他目录。

## 基于正式主分支的发布复核

发布候选以 ded421a 为基础，保留正式版已有的过滤原因检索、干扰项恢复定位以及其他未在开发目录同步的功能。合入时额外核对同条件刷新失败仍保持原队列位置、顶部合计显示“—”。切换查询时按任务、筛选、页码和队列隔离。发布验收使用以下目录约定，O 为本机独立发布证据目录，W 为候选仓库，P 为项目虚拟环境 Python。先对正式版与候选各自使用独立库，按同一版本依赖执行全量测试，或核对已有正式版全量测试输入与 Git 文件完全相同再复用。正式数据不参与自动化写入。

```sh
export W="$PWD" P="$PWD/backend/.venv/bin/python"
export QA_OUTPUT_DIR="$O/final" QA_DIST="$O/final/dist"
mkdir -p "$QA_OUTPUT_DIR"
D=docs/review-sales-20261220
"$P" docs/clean-export-specs-release-20261215/run-full-tests.py backend "$O/candidate-full.xml" > "$O/candidate-full.log" 2>&1
"$P" "$D/compare.py"
(cd frontend && node scripts/sync-manual.mjs --check && node node_modules/typescript/bin/tsc --noEmit && echo 'tsc --noEmit exit 0' > "$QA_OUTPUT_DIR/typescript.log" && node node_modules/vite/bin/vite.js build --outDir "$QA_DIST")
(cd frontend && find src -name '*.test.cjs' | sort | while read -r f; do if node "$f" >> "$QA_OUTPUT_DIR/frontend.log" 2>&1; then echo "PASS $f"; else echo "FAIL $f"; fi; done > "$QA_OUTPUT_DIR/frontend-results.log")
"$P" "$D/browser.py"
"$P" "$D/browser.py" --related
"$P" "$D/position.py"
QA_REUSE_BUILD=1 QA_PORT=18278 "$P" docs/filtered-position-acceptance-20261214/rerun.py
"$P" "$D/verify-release.py"
```

服务器仅使用已推送的 Git 版本构建和切换。在保留原镜像的前提下，仅叠加两个 API 模块以及通过测试的前端构建。验证所有 Python 源文件和 Nginx 用户读到的全部静态资源指纹。持发布锁切换并检查任务、容器配置与数据库版本。正式业务验证为只读查询，用独立 SQL 比较两组筛选和前20行销量以及干扰项汇总。公网仅打开登录页、核对资源和未登录访问限制。外部检查通过后才向部署进程发送 VERIFIED，超时或验证失败会调用 rollback.sh 回退两个镜像。
