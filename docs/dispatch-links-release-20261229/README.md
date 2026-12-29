# 链接核对发布

以生产和远端相同版本 344e0f4 建独立工作树，仅纳入链接核对、手册、问题记录、测试及发布工具。正式库无 DDL 和迁移。用户已明确仅本次允许原有失败和错误逐项一致、无新增问题且专项、前端及浏览器通过时发布。保留所有失败记录。

1. 从独立工作树执行。环境变量 O 指向本机本次发布证据绝对路径。记录 base.txt，按该提交归档到 O/base，以 docs/monthly-report-release-20261228/state.py 在后端容器内获取只读 preflight.json。正式版与候选版分别执行 docs/attribute-check-20261228/run-tests.py tests/ --junitxml=目标文件，使用同一虚拟环境与独立临时数据库。结果分别放入 O/base.xml 和 O/final/full.xml，保留两份完整日志。
2. 在候选版把 outputs/dispatch-links-20261228 指向 O/browser，按 docs/dispatch-links-20261228/rerun.py 执行专项、前端全量、构建和真实浏览器验收。保存与基线不同的前后端测试输入文件摘要为 tested.json，构建目录所有相对路径摘要为 build-digests.json。逐个核对待提交文件，确认测试结果符合本次授权后，以 CONFIRMED_EXISTING_FAILURES=yes 运行 check.py。审核 comparison.json，再提交并快进推送主分支。
3. 同环境执行 publish.py。仅从 Git 拉取已测试的提交，以旧镜像叠加两个后端文件及已验收的前端资源。先在内网临时 MySQL 8 验证链接查询，再获取共享发布锁，检查原版本、待执行任务、运行代码与配置。保留旧镜像标签用于回退。后端健康后切换清洗进程及前端。静态资源、域名和匿名权限验证失败时恢复旧镜像。确认通过后服务器快进至目标提交。最后独立复查服务状态与代码摘要。
