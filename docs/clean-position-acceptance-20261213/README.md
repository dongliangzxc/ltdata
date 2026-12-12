# 清洗任务处理后连续位置验收

在仓库根目录执行：

```sh
node frontend/src/pages/Match/index.position.test.cjs
node frontend/scripts/sync-manual.mjs --check
python3 docs/clean-position-acceptance-20261213/rerun.py
backend/.venv/bin/python docs/clean-position-acceptance-20261213/run-tests.py --frontend
backend/.venv/bin/python docs/clean-position-acceptance-20261213/run-tests.py
```

`rerun.py` 默认用当前源代码类型检查、生产构建，然后启动真实FastAPI与临时SQLite主库/分析库，运行Playwright实际页面与业务接口，下载手册和Excel，独立SQL核对，最后停止服务。不会连接正式数据库或写正式业务记录。默认端口8107；支持QA_SOURCE_ROOT、QA_OUTPUT_DIR、QA_PORT、QA_NODE、QA_PLAYWRIGHT、QA_CHROME。仅确认代码未变时可用QA_REUSE_BUILD=1。

`server.py` 可单独启动供本地查看临时页面，测试数据与账号均由该脚本创建。临时测试账号不应在正式环境创建或复用。环境清单与数据路径保存在输出目录environment.json。

本次使用冻结源 `outputs/clean-position-20261213/source-snapshot`，保证并行开发不改变已验收输入。最终源哈希、逐项结果、截图、Playwright轨迹、真实下载、API/SQL对照和自动化日志保存在同一输出目录。SQLite与正式MySQL不同；测试密码哈希改用PBKDF2，关闭远程模型、翻译、后台清洗及统计预热，业务API没有模拟。P10只延迟真实接口原始响应，用于重现迟到响应。

复核旧逻辑对照（冻结源必须已经存在）：

```sh
python3 docs/clean-position-acceptance-20261213/compare-baseline.py
node docs/clean-position-acceptance-20261213/verify-fix.cjs
```

改前重建只逆转本次前端改动，保留同一工作区已有功能；不能视为生产版本基线。后端本次没有修改，关联回归对同一份后端源码执行。详细范围、操作及预期见[测试用例](测试用例.md)，实际通过、失败及未覆盖见[验收结果](验收结果.md)。
