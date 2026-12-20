# 清洗任务 · 新建型号只需品牌

[影响范围与用例](测试用例.md) · [验收结果](验收结果.md)

从项目根目录使用 Node 20、项目虚拟环境、Chrome 和 Playwright。复跑每次使用新目录，保留改前基线。用同一套型号品牌回归脚本构建前端并运行测试。

```sh
export PATH="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin:$PATH"
export QA_OUTPUT_DIR="$PWD/outputs/clean-brand-only-20261220/retest-$(date +%Y%m%d-%H%M%S)"
D=docs/clean-brand-only-20261220
B=docs/model-brand-category-20261220
bash "$B/build.sh"
bash "$B/tests.sh" frontend
bash "$B/tests.sh" backend
cp outputs/clean-brand-only-20261220/baseline.xml "$QA_OUTPUT_DIR/"
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$QA_OUTPUT_DIR/import.xml" tests/test_models_import_p10.py tests/test_model_import_batches.py > "$QA_OUTPUT_DIR/import.log" 2>&1
backend/.venv/bin/python "$D/import-baseline.py" > "$QA_OUTPUT_DIR/import-baseline.log" 2>&1
backend/.venv/bin/python "$D/compare.py"
backend/.venv/bin/python "$D/browser.py"
```

后端关联套件如有失败会返回非零，仍需继续执行比对和其余命令。改前基线为本次修改前在当前工作区用同一脚本传 baseline 的结果。比较脚本单独列出既有失败、新增用例、状态变化及缺失项。不要在改后代码上覆盖基线。

浏览器脚本复用 [隔离服务](../create-model-layout-acceptance-20261214/server.py)，仅读取新建的临时库。主库和分析库使用 SQLite，测试账号使用 PBKDF2，文件目录独立，关闭清洗后台、翻译、统计预热和外部模型。只在重试用例中中止一次元数据请求，所有业务结果均来自真实接口。完成后停止服务。可用 QA_PORT、QA_CHROME、QA_PLAYWRIGHT 指定备用端口、Chrome 和 Playwright 模块。轨迹仅限临时账号本地验证。

手动预览可在构建后运行 `backend/.venv/bin/python "$D/browser.py" --preview`，打开[本地平板任务](http://127.0.0.1:8197/match?job_id=1)。临时账号 audit_admin 的测试密码见隔离服务脚本。进入待确认商品，点「新建型号」，选择验收品牌后点「创建」。预览随 Ctrl+C 停止。
