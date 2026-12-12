# 海外汇率发布（2026-12-13）

只发布汇率上传、按平台/国家最新月的USD/CNY展示、关联权限及同源手册，保留正式版本已有功能和运行matcher。先准备独立Git工作树，以正式镜像模块建立基线与候选；全量、类型、构建、真实隔离浏览器和独立MySQL验证后，本地提交推送，由服务器拉取已提交源码进行差量构建、迁移及切换。正式验收只读，不上传测试汇率或改业务数据。

用户在获知本次52项/84文件/14场景通过、全量73失败6错误且无新增后明确要求上线。沿用项目已确认的“完整复跑、既有失败逐项一致、无新增失败”发布标准，不声称全量全绿。

环境：`QA_RELEASE_DIR`指定本机证据根目录；`QA_BACKEND`指定从正式镜像派生的精确后端；`QA_OUTPUT_DIR`指定隔离验收输出。临时SQLite使用PBKDF2测试哈希，关闭后台清洗、LLM、翻译及统计预热；真实API和生产构建无模拟。MySQL演练单独在内部Docker网络、独立数据库运行，不访问生产RDS。

```sh
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/exchange-rates-release-20261213/ci.py baseline
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/exchange-rates-release-20261213/ci.py candidate
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/exchange-rates-release-20261213/compare.py
QA_OUTPUT_DIR=/absolute/evidence/candidate-frontend backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/run-tests.py --frontend
QA_BACKEND=/absolute/evidence/test-candidate/backend QA_OUTPUT_DIR=/absolute/evidence/isolated QA_PORT=18296 backend/.venv/bin/python docs/exchange-rates-acceptance-20261212/rerun.py
```

完整原始功能用例：[测试用例](../exchange-rates-acceptance-20261212/测试用例.md)。本轮正式结果补录至上一级发布记录；各阶段日志、源文件和静态产物指纹、MySQL记录、正式只读截图和下载手册保存在证据根目录。正式token仅在内存中使用，不保存trace/HAR。

正式只读验收及证据复核（需要具备现有SSH只读读取条件；不执行业务写入）：

```sh
QA_RELEASE_DIR=/absolute/evidence node docs/exchange-rates-release-20261213/production-browser.cjs
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/exchange-rates-release-20261213/verify-assets.py
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/exchange-rates-release-20261213/final-check.py
```

final-check.py使用既有data-before-switch/data-after-browser等证据，重新核对正式迁移版本、93模块、抽查数据、worker、六组浏览器结果、静态文件、模板和手册。它不访问正式服务，不获取或保存凭据。
