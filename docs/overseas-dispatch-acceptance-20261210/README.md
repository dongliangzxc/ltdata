# 海外分发、零命中与规则核对验收

一键重新构建并启动全新隔离环境、完成两个浏览器脚本及SQL核对：`backend/.venv/bin/python docs/overseas-dispatch-acceptance-20261210/rerun.py`。

本地修复，尚未上线。脚本使用当前前端构建、真实后端接口、独立SQLite数据库和临时文件目录；不接触正式库。

```sh
node frontend/scripts/sync-manual.mjs
cd frontend
node node_modules/typescript/bin/tsc --noEmit
node node_modules/vite/bin/vite.js build
cd ..
backend/.venv/bin/python docs/overseas-dispatch-acceptance-20261210/server.py
# 另一终端，保持8094端口的上述临时服务运行
/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node docs/overseas-dispatch-acceptance-20261210/browser.cjs
/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node docs/overseas-dispatch-acceptance-20261210/browser-related.cjs
backend/.venv/bin/python docs/overseas-dispatch-acceptance-20261210/check-data.py
# 验收结束后停止该临时服务。重新执行server.py创建全新隔离数据。
backend/.venv/bin/python -m pytest backend/tests/test_overseas_dispatch.py -q
backend/.venv/bin/python docs/overseas-dispatch-acceptance-20261210/run-tests.py
```

Playwright使用已安装的本机Chrome和Codex运行时依赖。输出位于outputs/overseas-dispatch-20261210，包含截图、实际下载样本、trace及逐项JSON。[用例与影响范围](用例与影响范围.md)。完整测试运行器创建临时主库/分析库，避免读取业务配置中的数据库。与修改前基线对照以本轮保存的dispatch_api.py快照为准，保留本轮开始前已有的其他工作区改动。
