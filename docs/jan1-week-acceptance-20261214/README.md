# 周度文件日期按元旦所在周转年周

当前改动仅本地，未部署、未重写正式存量数据。

复跑专项：

```sh
cd backend
.venv/bin/python -m pytest tests/test_jan1_year_weeks.py tests/test_weekly_periods.py tests/test_weekly_upload_selection.py -q
```

复跑前端全部：`node docs/jan1-week-acceptance-20261214/run-frontend.cjs`。

复跑隔离浏览器：`backend/.venv/bin/python docs/jan1-week-acceptance-20261214/rerun.py`。脚本先检查类型并构建当前UI，再使用随机端口、独立SQLite主/分析库和真实接口；预置临时管理员/受限/无权限账号，测试完停止本次服务。Node可用`QA_NODE`指定，浏览器依赖当前机器Playwright与Google Chrome安装路径（见browser.cjs）。无模拟业务接口。脚本还会在服务停止前自动执行links-browser.cjs和SQL/下载核对；也可在浏览器结束后执行`backend/.venv/bin/python docs/jan1-week-acceptance-20261214/check-data.py`核对SQL和下载文件。

后端全量：`backend/.venv/bin/python docs/jan1-week-acceptance-20261214/run-tests.py`。ISO规则对照加`--baseline`，仅在进程内回退日期/周数算法，不修改工作区、不连接正式库。两者结束后执行`backend/.venv/bin/python docs/jan1-week-acceptance-20261214/compare.py`生成逐项失败对照。

证据统一保存在`outputs/jan1-week-20261214`：专项/全量日志、JUnit、前端逐文件结果、构建与类型日志、浏览器逐项JSON、PNG、trace、实际Excel/手册下载及SQL核对。不包含正式账号凭据；临时账号只适用于新建本地数据库。

影响和完整操作用例见[用例与影响范围.md](用例与影响范围.md)，实际覆盖结论见[验收结果.md](验收结果.md)。
