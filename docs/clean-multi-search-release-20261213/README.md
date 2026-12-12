# 商品ID与多条件搜索发布（2026-12-13）

用户知悉本地验收结果与既有失败后明确要求上线。沿用已确认的发布口径：完整执行正式运行基线及精确候选，逐项比较既有失败，新增失败为零；不把全量称为全绿。

从正式0d4472a建立，准备期间合入9b51127连续处理位置修复，再复跑全部前端及隔离验收；在此基础上独立Git工作树，只发布商品ID与多条件OR搜索（复核队列、统计、批量查询及干扰存档）、粘贴多行、手册和测试。保留已上线汇率、国家中文、筛选计数、规格排序、自动保存等，以及当前运行镜像中的matcher。排除原工作区其他在途功能。

运行镜像93份Python模块只读提取和哈希核对；候选只替换match_api.py、rules_api.py，增加review_search.py。前端按本工作树生产构建验收。无迁移，p89和数据结构不变；API与前端切换，worker不更新。正式验收只读，全部业务写操作由浏览器拦截，不创建正式测试账号，不保存token/正式trace/HAR。

精确候选完整后端回归：

```sh
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/clean-multi-search-release-20261213/ci.py baseline
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/clean-multi-search-release-20261213/ci.py candidate
QA_RELEASE_DIR=/absolute/evidence backend/.venv/bin/python docs/exchange-rates-release-20261213/compare.py
```

证据目录内test-baseline/backend包含哈希一致的正式运行源码，test-candidate/backend只替换声明的三个模块；两侧完整复制同版本tests、sample_data、sql、alembic及alembic.ini。公共测试按相同文件分片，候选额外运行本次118项。补齐测试资源后完整重跑，不跳过收集失败用例，不修改业务代码/断言迁就基线问题。

真实Playwright/API/SQL/手册下载：

```sh
QA_BACKEND=/absolute/evidence/test-candidate/backend \
QA_OUTPUT_DIR=/absolute/evidence/isolated QA_DIST=/absolute/evidence/ui-final QA_PORT=18297 \
backend/.venv/bin/python docs/clean-multi-search-acceptance-20261213/rerun.py
```

完整前端脚本、类型及构建一起执行；关联旧流程使用本目录related-server.py及原review-search-counts浏览器/SQL脚本，设置QA_BACKEND选择精确候选。开发用例见同级clean-multi-search-acceptance目录；精确发布结果在上级发布记录补录，不能用开发目录的其他在途功能测试代替发布候选。

部署：本地测试→Git提交推送→服务器拉取已提交代码→声明输入、所有Python模块及静态产物哈希核对→继承当前镜像构建差量→独立内部网络MySQL8严格模式真实HTTP验证→检查无新增在途任务→切换API和前端→环境/worker/数据采样核对→正式只读Playwright及公网资源哈希核对。全程使用公共发布锁；正式基线变化即停止，不能覆盖并发发布。

mysql-check.sh只创建独立内部网络和临时MySQL，验证七字段OR、ID文本/通配符转义、列表/统计/批量预览、真实MySQL排序分页/价格销量、干扰存档、批量忽略/恢复、排除后逐条撤销、确认映射及任务权限；结束删除临时容器和网络，不访问正式RDS。无数据库升级或降级操作。

部署、回退脚本和所有业务改动在本地提交后才由服务器拉取。回退脚本恢复旧API/前端镜像，不改数据库或worker。正式只读不能代替实际业务写入；写入和状态流转在隔离环境验证。未进行生产压力、多用户并发或全库逐字节对比。
