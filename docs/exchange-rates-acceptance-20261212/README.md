# 海外月度汇率验收

在项目根目录执行：

```sh
backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/run-tests.py
backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/run-tests.py --frontend
backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/run-tests.py --full
# 最终代码全量，也可分4组，在4个独立数据库执行所有测试文件
backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/run-full.py
backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/rerun.py
node frontend/scripts/sync-manual.mjs --check
```

`rerun.py`构建当前UI、启动真实FastAPI、临时SQLite主库/分析库及独立文件目录。Playwright真实登录、上传/下载/切换币种/确认删除/普通及越权访问；SQL和Excel由独立脚本再次核对。默认端口18196，可通过`QA_PORT`修改；`QA_NODE`、`QA_PLAYWRIGHT`、`QA_CHROME`、`QA_OUTPUT_DIR`可覆盖本机依赖位置。`QA_REUSE_BUILD=1`仅在确认源码及构建未变化时使用。结束时停止测试服务。

测试账号由脚本生成，仅在隔离库有效。PBKDF2替代正式密码哈希；关闭LLM、翻译、后台清洗及统计预热，业务接口真实执行，不连接正式库。正式MySQL和SQLite差异见测试用例与验收结果。

输出统一保存到`outputs/exchange-rates-20261212/`，包含自动化日志/JUnit、Playwright轨迹、截图、模板/常规导出/匹配结果导出/手册下载、SQL核查及环境路径。`QA_BACKEND`可指定改前快照以复跑既有失败；不把未覆盖项计作通过。
