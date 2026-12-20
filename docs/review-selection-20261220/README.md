# 复核队列批量选择的本地复跑

从仓库根目录运行，使用本机 Node 20、前端依赖、Python 虚拟环境、Playwright 和 Chrome。需要允许监听 127.0.0.1。脚本在临时目录新建 SQLite 主库、分析库以及上传和导出目录。默认只使用隔离数据及本地测试账号，轨迹留在本机。

```sh
export QA_NODE="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node"
export PATH="$(dirname "$QA_NODE"):$PATH"
export QA_OUTPUT_DIR="$PWD/outputs/review-selection-20261220/recheck-$(date +%Y%m%d-%H%M%S)"
export QA_DIST="$QA_OUTPUT_DIR/dist"
export QA_BASELINE="$PWD/outputs/review-selection-20261220/baseline"
D=docs/review-selection-20261220
R=docs/review-fields-20261220
P=backend/.venv/bin/python
mkdir -p "$QA_OUTPUT_DIR/legacy"
node frontend/scripts/sync-manual.mjs --check
(cd frontend && npx --no-install tsc --noEmit && npm run build -- --outDir "$QA_DIST")
"$P" docs/review-sales-20261220/run-tests.py --frontend
"$P" "$R/tests.py" > "$QA_OUTPUT_DIR/backend-tests.log" 2>&1
QA_OUTPUT_DIR="$QA_OUTPUT_DIR/legacy" "$P" "$R/tests.py" --legacy > "$QA_OUTPUT_DIR/legacy/backend-tests.log" 2>&1
"$P" "$D/browser.py"
"$P" "$D/related.py"
"$P" "$D/related.py" --batch
"$P" "$D/related.py" --related
QA_PORT=29483 "$P" "$D/related.py" --position
"$P" "$D/verify.py"
```

后端主回归有失败时会返回非零，请检查日志并继续独立用例。对照目录需包含开发开始时用同一 tests.py 生成的 backend-tests.xml。相同后端代码可将 QA_OUTPUT_DIR 指到新的基线目录运行一次生成。专项脚本使用销量验收的隔离服务、登录与跟踪流程，新增三组样本及操作，浏览器退出后比对实际数据库。

## 交互入口

完成构建、设置上述变量后，单独运行以下命令，打开 interactive/environment.json 的 url，使用隔离账号 amount_admin 和测试口令 LocalAudit123! 登录，进入 /match?job_id=1，选择「已匹配」「已人工确认」「已排除」。结束后按 Ctrl+C 关闭。

```sh
QA_OUTPUT_DIR="$QA_OUTPUT_DIR/interactive" "$P" "$D/server.py"
```

[执行用例](测试用例.md) · [验收结果](验收结果.md)

## 同时有其他人更新手册时

本次在 outputs/review-selection-20261220/final/source 保存了浏览器验收使用的前端源码及对应的手册。独立版本构建后将 QA_OUTPUT_DIR 设为 final 的绝对路径运行各个浏览器脚本。脚本若找到 source/docs/使用手册.md 会逐字节比对该构建对应的文档。只在本次证据布局下，检查全套结果时将 QA_OUTPUT_DIR 改回上一级目录并设置 QA_BROWSER_DIR="$QA_OUTPUT_DIR/final"。常规复跑不需要此步骤。设置 QA_CHROME 可使用本机 Playwright Chromium Headless Shell。B04、B05 在队列从空变为非空时先等待目标数量再切换。相关脚本保留原来对数量、顺序、恢复、导出和权限的断言。

在最新工作区另行构建并按上面的「交互入口」启动隔离服务后，可用下列命令核对三个队列及当前下载版。使用未修改的样本，保留服务运行，并从另一个终端设置相同的 QA_OUTPUT_DIR。

```sh
node frontend/scripts/sync-manual.mjs --check
node docs/review-selection-20261220/manual.cjs
```
