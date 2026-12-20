# 批量上传量价复跑

在仓库根目录运行。使用项目 Python 3.12 虚拟环境、兼容 passlib 的 bcrypt 4、Playwright Chromium、Node 20 和前端依赖。若依赖在独立目录，用 PYTHONPATH、PLAYWRIGHT_BROWSERS_PATH 分别指定依赖和浏览器路径。临时账号只能用于脚本创建的隔离库。浏览器脚本要求本地端口 5178 和 8765 空闲。

```sh
D=docs/match-upload-20261220
O="$PWD/outputs/match-upload-20261220/replay-$(date +%Y%m%d-%H%M%S)"
P=backend/.venv/bin/python
mkdir -p "$O"
node frontend/scripts/sync-manual.mjs --check
(cd frontend && node node_modules/typescript/bin/tsc --noEmit && node node_modules/vite/bin/vite.js build --outDir "$O/dist")
"$P" "$D/focused.py" --junitxml="$O/focused.xml"
"$P" "$D/run-browser.py" "$O"
QA_OUTPUT_DIR="$O" QA_NODE="$(command -v node)" "$P" docs/review-sales-20261220/run-tests.py --frontend
QA_OUTPUT_DIR="$O" "$P" docs/review-sales-20261220/run-tests.py --full > "$O/backend.log" 2>&1
```

改前对照另将 QA_BACKEND 指向改前后端目录，QA_OUTPUT_DIR 指向 "$O/baseline"，用相同依赖和全量命令生成基线。执行 `"$P" "$D/compare.py" "$O"` 输出逐项对照。JUnit 对预期失败和意外通过的分类与 pytest 终端不同，统计以终端为准。

## 迁移说明

发布版基于正式迁移 p93a1b2c3d4e5，sales_coeff_14_4 将 match_results.sales_coefficient 扩至 NUMERIC(14,4)。先迁移再启用新 API。回滚应用保留宽字段和新迁移版本，不截断系数。只有在线检查所有存量值均可回退后才能缩小字段。
