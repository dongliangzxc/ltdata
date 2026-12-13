# 海外价格、销额模糊匹配

[用例与影响范围](用例与影响范围.md)记录依赖追踪、前置条件、操作和预期；[验收结果](验收结果.md)记录实际执行范围、失败及未覆盖项。

在项目根目录运行：

```sh
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py
node docs/overseas-fuzzy-acceptance-20261213/run-frontend.cjs
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/rerun.py
```

浏览器脚本使用当前源码构建的前端、完整真实后端、独立SQLite主库/分析库及临时文件目录，不使用业务接口模拟。自动在8079启动并结束；`QA_OUTPUT_DIR`可指定证据目录，`QA_SKIP_BUILD=1`仅在已构建当前源码时使用。全量后端的`run-tests.py`主动隔离数据库，避免旧测试在收集阶段访问本地MySQL；可以追加后端路径、JUnit路径及pytest用例参数。前端逐项执行全部测试文件，即使某项失败也保留其他模块执行结果。

全部截图、Playwright轨迹、实际下载Excel/手册、SQL核对、接口结果、测试日志和JUnit均在项目`outputs/overseas-fuzzy-20261213/`；其中`source-build-manifest.json`记录验收源码和构建文件哈希。测试账号只存在于隔离环境。没有正式环境写入、提交或部署。

基线对照：在其他在途代码保持不变时，`prepare-baseline.py`仅撤销本次四处业务改动；两个本次开始前干净的文件从HEAD恢复，亚马逊定位和补充模板适配采用精确逆向替换。之后可运行：

```sh
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/prepare-baseline.py
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py outputs/overseas-fuzzy-20261213/baseline/backend outputs/overseas-fuzzy-20261213/baseline-full.xml tests/ --ignore=tests/test_overseas_fuzzy_mapping.py
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/compare-results.py
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/write-report.py
```

本次已保留基线副本；其中没有正式配置文件。新增回归本身在基线另行运行，预期复现旧问题，不放入基线“现有测试”对照统计。候选全部92个前端测试都执行，三个失败文件也已在基线逐项重跑，证据为frontend-baseline-failures.json。
