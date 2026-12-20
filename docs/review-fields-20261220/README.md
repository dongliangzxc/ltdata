# 清洗任务多字段筛选复跑

从项目根目录运行，使用 Node 20、项目依赖、Python 虚拟环境、Playwright 和本机 Google Chrome。验收进程需监听本机回环地址。使用新输出目录避免覆盖原始证据。

```sh
export QA_NODE="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node"
export QA_OUTPUT_DIR="$PWD/outputs/review-fields-20261220/recheck-$(date +%Y%m%d-%H%M%S)"
export QA_DIST="$QA_OUTPUT_DIR/dist"
mkdir -p "$QA_OUTPUT_DIR/legacy"
D=docs/review-fields-20261220
P=backend/.venv/bin/python
R=docs/review-sales-20261220
"$QA_NODE" frontend/scripts/sync-manual.mjs --check
(cd frontend && "$QA_NODE" node_modules/typescript/bin/tsc --noEmit && "$QA_NODE" node_modules/vite/bin/vite.js build --outDir "$QA_DIST")
"$P" "$R/run-tests.py" --frontend
"$P" "$D/tests.py" > "$QA_OUTPUT_DIR/backend-tests.log" 2>&1
QA_OUTPUT_DIR="$QA_OUTPUT_DIR/legacy" "$P" "$D/tests.py" --legacy > "$QA_OUTPUT_DIR/legacy/backend-tests.log" 2>&1
"$P" "$D/browser.py"
"$P" "$D/browser.py" --batch
"$P" "$D/browser.py" --related
QA_PORT=28493 "$P" "$D/position.py"
"$P" "$D/verify.py"
```

后端主回归沿用销量测试的隔离数据库初始化和关联文件清单，补入本次新增测试和品牌行用例。保留既有失败时该命令返回非零，查看日志后继续其余命令。仅检查本次与品牌行可用 `tests.py --new`，请另指定 QA_OUTPUT_DIR。改前基线为修改业务代码前运行 `docs/review-sales-20261220/run-tests.py` 的结果。比较脚本默认读取首次验收的 baseline，可设置 QA_BASELINE 指向含改前 backend-tests.xml 的目录。

每轮浏览器验收新建临时主库、分析库、上传导出目录和测试账号。复用销量、销售额排序与连续定位场景，原脚本不变。适配右上角原因选择器与新建型号的可见品牌选项。可按需设置 QA_PORT 使用空闲端口。跟踪包只在本机保存。

## 本地交互入口

准备上述环境变量和构建后，单独运行以下命令。服务保持到按 Ctrl+C，使用测试脚本中仅本地生成的 amount_admin 测试账号。打开 QA_OUTPUT_DIR/interactive/environment.json 中的 url，登录后进入 `/match?job_id=1` 或 `/brand-clean?clean_job_id=1`。主任务可试商品名称 AMOUNT-main、原品牌 QA 和销量下限80。干扰项可用过滤原因「金额排序」和商品名称 FILTER-AMOUNT-00。

```sh
QA_OUTPUT_DIR="$QA_OUTPUT_DIR/interactive" "$P" docs/sales-amount-sort-acceptance-20261214/server.py
```

[影响与用例](测试用例.md) · [验收结果](验收结果.md)

## 正式候选版补充复跑

在上面的环境中设置 QA_SOURCE_ROOT 为项目根目录的绝对路径，QA_PYTHON 为项目虚拟环境中 python 的绝对路径。继续复跑历史复核及干扰项恢复流程。全量后端需要独立数据库，使用与基准相同的全量入口。

```sh
export QA_SOURCE_ROOT="$PWD" QA_PYTHON="$PWD/backend/.venv/bin/python"
QA_REUSE_BUILD=1 QA_PORT=28520 "$P" docs/filtered-position-acceptance-20261214/rerun.py
mkdir -p "$QA_OUTPUT_DIR/brands"
ln -s "$QA_DIST" "$QA_OUTPUT_DIR/brands/dist"
QA_OUTPUT_DIR="$QA_OUTPUT_DIR/brands" QA_PORT=28621 "$P" docs/model-brand-category-20261220/browser.py
mkdir -p "$QA_OUTPUT_DIR/resize"
ln -s "$QA_DIST" "$QA_OUTPUT_DIR/resize/dist"
QA_OUTPUT_DIR="$QA_OUTPUT_DIR/resize" QA_PORT=28722 "$P" docs/create-model-resize-20261220/browser.py
"$P" docs/clean-export-specs-release-20261215/run-full-tests.py backend "$QA_OUTPUT_DIR/candidate-full.xml"
```

发布核验使用独立目录 O，W 指向候选版源码。将原版本的 baseline.xml 与候选版的 candidate-full.xml 放在 O 下，运行 compare.py 逐项比较。页面与前端结果放在 O/live，verify-release.py 会校验测试输出、浏览器跟踪文件、手册、数据库与构建资源。发布脚本仅供本次指定基准使用。详见[发布复核](发布复核.md)。
