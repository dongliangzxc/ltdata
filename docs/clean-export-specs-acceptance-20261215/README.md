# 清洗导出旧属性名兼容验收

从项目根目录运行：

```sh
backend/.venv/bin/python -m pytest backend/tests/test_exporter_spec_aliases.py backend/tests/test_exporter.py backend/tests/test_export_api.py backend/tests/test_export_completion.py backend/tests/test_custom_fields.py -q
node frontend/scripts/sync-manual.mjs --check
node frontend/src/pages/Manual/index.export-spec-aliases.test.cjs
cd frontend
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/typescript/bin/tsc --noEmit
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/vite/bin/vite.js build
cd ..
backend/.venv/bin/python docs/clean-export-specs-acceptance-20261215/server.py
# 另一终端
node docs/clean-export-specs-acceptance-20261215/browser.cjs
node docs/clean-export-specs-acceptance-20261215/reviewed-browser.cjs
```

隔离服务http://127.0.0.1:8128，账号export_admin/export_reader/export_denied，密码LocalAudit123!。每次重启server.py创建全新临时数据库；浏览器脚本包含维护测试机型的步骤，重复运行应先重启。

全量自动化：`backend/.venv/bin/python docs/clean-export-specs-acceptance-20261215/run-tests.py`；加`--baseline`以保存的修改前exporter运行同一套测试。脚本强制临时SQLite，避免测试模块在导入时连接本机默认MySQL。

隔离fixture已保存为本目录`fixtures.json`，无须连接正式数据库。旧文件样本的修改前exporter自动从Git的1fc06a7读取，也可设置QA_BASELINE_EXPORTER。服务支持QA_BACKEND、QA_OUTPUT_DIR、QA_PORT、QA_DIST；浏览器支持QA_OUTPUT_DIR、QA_PYTHON。本目录check-production-workbook.py只检查既有正式文件，不创建导出或变更业务数据。

依赖现有Playwright和Chrome。所有浏览器请求访问真实本机API，不mock。站内与下载版手册由同一content.json生成。
