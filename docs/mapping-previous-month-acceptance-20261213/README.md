# 复跑入口

从仓库根执行：

```sh
backend/.venv/bin/python docs/mapping-previous-month-acceptance-20261213/rerun.py
backend/.venv/bin/python docs/mapping-previous-month-acceptance-20261213/run-tests.py
backend/.venv/bin/python docs/mapping-previous-month-acceptance-20261213/run-frontend.py
```

第一条运行类型检查、独立目录生产构建、真实后端和Playwright；使用8119端口、独立SQLite主库/分析库/上传下载目录和临时测试账号，退出后停止服务。第二条完整后端测试也使用隔离配置。Node默认本机Node20，可用QA_NODE修改；Playwright与Chrome路径见browser.cjs，迁移机器时需调整。不会接触正式平台，不部署，不提交。

证据位于outputs/mapping-previous-month-20261213，含逐项browser-results.json、截图、trace.zip、手册下载、服务日志、JUnit及全量测试日志。最终覆盖、失败与限制见同目录验收结果.md。

上线需执行p91迁移，并同步发布API、清洗worker、前端。仅本地手册更新不代表线上手册更新。原启用存量切自动、未标注年月不默认参与匹配，需要按手册补月或人工启用。
