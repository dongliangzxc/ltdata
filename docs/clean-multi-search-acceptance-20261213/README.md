# 复跑

在仓库根目录执行（默认使用已有项目虚拟环境、本机Node20、Playwright和Chrome）：

```sh
backend/.venv/bin/python docs/clean-multi-search-acceptance-20261213/rerun.py
```

会类型检查并构建当前前端，在8097端口启动真实后端，创建全新临时SQLite库及目录，执行Playwright和独立SQL核对，再关闭服务。产物在 `outputs/clean-multi-search-20261213/`，包括环境说明、浏览器逐项结果、截图、trace、下载手册、数据库前后快照、构建与服务日志。不访问正式库，不包含正式账号凭据。

重跑关联旧流程（须先完成上面的构建）：

```sh
QA_SKIP_BUILD=1 QA_PORT=8098 \
QA_OUTPUT_DIR="$PWD/outputs/clean-multi-search-20261213/related-browser" \
QA_DIST="$PWD/outputs/clean-multi-search-20261213/ui" \
backend/.venv/bin/python docs/review-search-counts-acceptance-20261212/rerun.py
```

自动化关联回归：

```sh
cd backend
.venv/bin/python -m pytest tests/test_review_multi_search.py tests/test_match_api.py tests/test_match_bulk_correction.py tests/test_match_search_counts.py tests/test_match_series_filter.py tests/test_match_transfer.py tests/test_intervention_rules_api.py tests/test_filtered_items_sort.py tests/test_rules_api_permissions.py -q
```

前端按CLAUDE.md逐个运行全部`*.test.cjs`；站内手册源更新后运行 `node frontend/scripts/sync-manual.mjs`。完整用例、影响分析、环境差异与覆盖限制见同目录文档。环境变量`QA_PORT`、`QA_OUTPUT_DIR`、`QA_DIST`、`QA_NODE`、`QA_PLAYWRIGHT`、`QA_CHROME`可覆盖本机默认值。`QA_SKIP_BUILD=1`仅复用已有当前构建。
