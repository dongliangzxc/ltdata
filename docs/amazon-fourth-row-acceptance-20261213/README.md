# 海外亚马逊第4行表头验收

[用例与影响范围](用例与影响范围.md) · [最终发布记录](../amazon-fourth-row-release-20261213.md)

仅唯一识别的亚马逊文件名启用跳行规则。后端测试在backend/tests/test_amazon_fourth_row.py和test_amazon_report_header.py；前端真实警告组件渲染和手册一致性用例随全量运行。测试依赖：`uv pip install --python backend/.venv/bin/python -r backend/requirements-test.txt`。

完整后端：`backend/.venv/bin/python docs/amazon-fourth-row-acceptance-20261213/run-tests.py`。脚本自动使用临时SQLite主/分析库及独立上传/导出目录；参数可指定后端路径、JUnit路径和测试目标。

隔离浏览器复跑（需原1742行产品看板本地样本）：

```sh
QA_OUTPUT_DIR=/独立证据目录 AMAZON_SAMPLE=/原始报告.xlsx backend/.venv/bin/python docs/amazon-fourth-row-acceptance-20261213/rerun.py
```

QA_BACKEND_ROOT可选正式运行代码的本地副本，端口8067；使用当前前端生产构建、真实API和独立数据库，不模拟业务接口。Node默认本机Node20，可用QA_NODE覆盖；Playwright及Chrome路径见browser.cjs，换机器需调整。临时账号及PBKDF2、进度同事务、同步清洗、关闭LLM/翻译/预热仅用于隔离验收，不代表MySQL并发已覆盖。

完整脚本含B01—B16：原报告、质量取消/接受、查询/下载、重复、工作表/维度、错误文件、八平台旧格式、月周隔离、分发、清洗/补充、权限、手册搜索下载、窄视口、三格式第4行、原行号及十种非Amazon/歧义边界；check-data.py独立逐条核对1742条SQL及三格式样本。敏感样本、下载、截图、数据库和trace仅保存在outputs。
