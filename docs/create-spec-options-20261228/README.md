# 新建型号属性下拉

参见[测试用例](测试用例.md)和[验收记录](验收结果.md)。在项目根目录运行。使用新输出目录，已有开发依赖、Chrome 及 Playwright。可用 QA_CHROME、QA_PLAYWRIGHT 覆盖可执行文件和模块路径。

```sh
export PATH="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin:$PATH"
export QA_OUTPUT_DIR="$PWD/outputs/create-spec-options-20261228/run-$(date +%Y%m%d-%H%M%S)"
export QA_PORT=8247
D=docs/create-spec-options-20261228
B=docs/model-brand-category-20261220
backend/.venv/bin/python "$D/snapshot.py"
cd "$QA_OUTPUT_DIR/source"
bash "$B/build.sh"
cp docs/使用手册.md "$QA_OUTPUT_DIR/built-manual.md"
bash "$B/tests.sh" frontend
backend/.venv/bin/python "$D/browser.py"
backend/.venv/bin/python docs/review-sales-20261220/run-tests.py --full > "$QA_OUTPUT_DIR/full.log" 2>&1
```

从项目根目录单独复跑规格查询测试可用以下命令。

```sh
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$QA_OUTPUT_DIR/specs.xml" tests/test_creation_spec_suggestions.py tests/test_spec_suggestions.py
```

全量对照使用原始证据目录下的 baseline/source，保留改动前文件。要复跑到新目录，先将原始 baseline 目录复制到新输出目录，保持其 source 下依赖软链接有效。再于项目根目录执行以下命令。已有失败会让 pytest 返回非零，比较脚本单独执行。full.sh 只替换本功能的三个后端文件，其他并行工作不进入对比。

```sh
bash docs/create-spec-options-20261228/full.sh
backend/.venv/bin/python docs/create-spec-options-20261228/compare.py
```

## 本地体验

在完成构建的上述 source 目录运行 `backend/.venv/bin/python docs/create-spec-options-20261228/browser.py --preview`。打开[带商品图片的任务](http://127.0.0.1:8247/match?job_id=5)或[产品属性管理](http://127.0.0.1:8247/models)。账号 audit_admin，临时口令见[隔离服务](../create-model-layout-acceptance-20261214/server.py)。选择「已匹配」首条商品，点「新建型号」，点击「产品类型」搜索或输入。Ctrl+C 停止。预览另用新目录或先保留 environment.json 和服务日志。

独立 SQLite 主库、分析库、上传和导出目录，临时 PBKDF2 口令、测试图片，关闭清洗后台、翻译、统计预热、外部模型。D1 暂缓一次请求再放行，D2 主动中断一次查询进行网络异常验证。其余使用真实接口。轨迹含本地测试登录态，只供本地复核。

对已完成的浏览器验收可用 `backend/.venv/bin/python docs/create-spec-options-20261228/browser.py --verify` 再次只读核对，前提是临时库尚在。本轮另以项目 `GOMAXPROCS=2 node docs/create-model-resize-20261220/build-isolated.cjs` 构建最新集成快照，再执行同一浏览器脚本。全量测试中遇到测试依赖缺失或子进程超时的四项可在含 baseline 和 candidate 的目录上使用 `bash docs/create-spec-options-20261228/recheck.sh` 逐一复核。
