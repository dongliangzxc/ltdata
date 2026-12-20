# 机型核对表导出回归

从项目根目录运行，需项目虚拟环境、Node、前端依赖、Playwright 及 Chrome。可用 QA_PLAYWRIGHT、QA_CHROME、QA_NODE 指定路径。脚本仅使用临时账号、本机回环地址和独立 SQLite 库，退出时关闭服务。下载样本、截图、日志和轨迹在 QA_OUTPUT_DIR/browser 下。

```sh
export QA_OUTPUT_DIR="$PWD/outputs/model-review-export-20261220"
mkdir -p "$QA_OUTPUT_DIR"
node frontend/scripts/sync-manual.mjs --check
(cd frontend && node_modules/.bin/tsc --noEmit && node_modules/.bin/vite build --outDir "$QA_OUTPUT_DIR/dist")
backend/.venv/bin/python docs/review-sales-20261220/run-tests.py --frontend
backend/.venv/bin/python docs/review-sales-20261220/run-tests.py
(
  cd backend
  runtime=$(mktemp -d)
  export DATABASE_URL="sqlite:///$runtime/main.db" ANALYTICS_DATABASE_URL="sqlite:///$runtime/analytics.db"
  export EXPORT_DIR="$runtime/exports" UPLOAD_DIR="$runtime/uploads"
  .venv/bin/python -m pytest tests/test_model_review_export.py -q --tb=short
)
backend/.venv/bin/python docs/model-review-export-20261220/browser.py
```

关联回归复用处理工作台的测试清单，包含原有 test_model_review.py。改前比对用同一脚本，QA_BACKEND 指向改前 app、alembic 和 tests 副本，QA_OUTPUT_DIR 指向独立基线目录。比较脚本按测试类名和用例名对照 JUnit XML。大批量并发、生产数据库及代理超时不由此环境模拟。

## 发布前验证

本次在以线上提交为基准的独立目录运行。O 为新的证据目录绝对路径，W 为该仓库路径，P 为后端虚拟环境 Python，QA_NODE 指向 Node 20。将基准提交的完整 JUnit 报告作为 baseline.xml。使用现有完整测试入口创建隔离环境，保留原有超时、断言和失败记录。

```sh
export QA_OUTPUT_DIR="$O/live"
mkdir -p "$QA_OUTPUT_DIR"
"$P" docs/clean-export-specs-release-20261215/run-full-tests.py backend "$O/candidate-full.xml" > "$O/candidate-full.log" 2>&1
"$P" docs/model-review-export-20261220/compare-full.py
"$QA_NODE" frontend/scripts/sync-manual.mjs --check
(cd frontend && node_modules/.bin/tsc --noEmit && echo 'tsc --noEmit exit 0') > "$O/typescript.log" 2>&1
(cd frontend && node_modules/.bin/vite build --outDir "$QA_OUTPUT_DIR/dist") > "$O/build.log" 2>&1
"$P" docs/review-sales-20261220/run-tests.py --frontend
"$P" docs/model-review-export-20261220/browser.py
```

发布脚本仅用于本次版本。gate.py 比对本地源码清单、基准服务文件摘要、全量测试结果和隔离下载。package.py 在提交后比对文件并打包，publish.py 要求远端主分支等于验收提交，由服务器拉取该提交并用现有镜像构建。switch.py 持有发布锁执行切换，同时通过 public.cjs 检查正式域名。核验失败时恢复前一版镜像。正式库检查仅执行只读查询，不创建正式测试批次。
