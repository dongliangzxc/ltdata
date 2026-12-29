# 历史库占位型号发布核验

基于生产提交 1a8e88d 的独立工作树，保留现有映射月份版本和清洗任务逻辑。本次修改历史库解析、存量历史复用判断和只清洗品牌的只读参考，修正批次下载及同步使用手册。快手指南仅由共享源同步修订日期。无需正式库迁移，不自动补传、修复存量或重跑任务。

## 发布前

1. 从 Git 精确归档生产版本至证据目录的 base。用 docs/monthly-report-release-20261228/state.py 在生产后台容器中只读获取 preflight.json。对照服务器 HEAD、远程主分支及本地工作树基线，保存 base.txt。
2. 以 O 为本次证据目录绝对路径。两份源码各运行项目虚拟环境的 Python 和 docs/attribute-check-20261228/run-tests.py tests/ --junitxml=目标文件，分别保留 base.xml、final/full.xml 及原始日志。check.py 对照同名用例的状态、异常和断言，排除动态内存地址及 SQL 参数。额外 4 条必须通过。既有失败须有用户明确例外授权才可放行，不得视作通过。
3. 以 QA_OUTPUT_DIR=$O/browser 按[复跑入口](../history-placeholder-20261229/README.md)运行合成表、前端全量、类型检查、构建和浏览器核对。专项使用上述隔离测试入口跑 historical_import、historical_matcher、review_fields、mapping_previous_month、matcher、match_transfer、matcher_url_batches、mapping_month_versions、repair_power_bank、fix_power_bank_cross_category 共 245 项，保存 focused.xml。另以本地缓存 bcrypt 4.0.1 跑 auth_api、auth_downloads 及 clean_api 中的 brand_rows 与 rerun_with_current_rules 共 16 项，保存 related.xml。核对数据库、下载手册及两份浏览器轨迹。
4. 保存本次前后端输入和构建资源 SHA-256 到 tested.json、build-digests.json。仅暂存审核过的变更，校验 check.py。通过提交条件后提交并快进推送主分支，不强推。

## 切换和回退

从独立工作树调用 publish.py，校验远端、待部署版本与测试材料一致。服务器从 Git 拉取该版本，并校验前端构建文件。以当前正式镜像为基础，仅加入校验过的 4 个后台文件。切换前用独立网络和临时 MySQL 8.0.36 演练占位导入、有效型号更新、真实冲突及上月品牌参考。获取正式发布锁，复核运行配置、队列、原镜像与代码。保留原镜像标签，依次更新 API、清洗进程及前端。切换阶段校验失败自动恢复原镜像。核实公网资源、入口与匿名接口权限后快进生产工作目录。最后执行 postflight.sh，独立复查生产运行摘要与健康状态。
