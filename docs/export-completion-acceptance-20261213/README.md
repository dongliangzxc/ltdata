# 成品导出完成条件验收

在仓库根目录运行：

```sh
node frontend/src/pages/Match/index.export-completion.test.cjs
node frontend/src/pages/Export/index.completion.test.cjs
node frontend/scripts/sync-manual.mjs --check
backend/.venv/bin/python docs/export-completion-acceptance-20261213/run-tests.py --completion
backend/.venv/bin/python docs/export-completion-acceptance-20261213/run-tests.py --frontend
backend/.venv/bin/python docs/export-completion-acceptance-20261213/run-tests.py
backend/.venv/bin/python docs/export-completion-acceptance-20261213/run-tests.py --full
backend/.venv/bin/python docs/export-completion-acceptance-20261213/rerun.py
backend/.venv/bin/python docs/export-completion-acceptance-20261213/check-data.py
backend/.venv/bin/python docs/export-completion-acceptance-20261213/final-verification.py
```

`rerun.py` 类型检查、构建当前前端，启动当前真实后端、临时SQLite主库/分析库，运行Playwright登录、处理、核对、下载、权限及手册检查，保存截图、轨迹和逐项结果，然后停止服务。默认端口8126；支持QA_SOURCE_ROOT、QA_OUTPUT_DIR、QA_PORT、QA_NODE、QA_PLAYWRIGHT、QA_CHROME。确认前端未变时才可设置QA_REUSE_BUILD=1。

`server.py` 可独立启动供查看，地址及临时数据路径在输出目录environment.json，不使用正式账号或正式数据库。实际环境差异记录在该清单。校验完成后所有账号、文件和记录均可随临时目录删除。脚本未模拟业务接口。

按[测试用例](测试用例.md)界定关联范围；[验收结果](验收结果.md)列出实际通过、失败、基线对照和未覆盖项。全量测试含已知既有失败时不得描述为全量通过，不提交、不推送、不部署。

基线复跑：`backend/.venv/bin/python docs/export-completion-acceptance-20261213/compare-baseline.py --prepare`，然后运行不带参数的同一脚本。基线保留本次开始前工作区其他未提交功能，只移除本次后端完成条件；不是正式平台版本。
