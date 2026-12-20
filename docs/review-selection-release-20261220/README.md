# 清洗任务已处理队列批量选择发布核验

基准 6143a4f。仅更新 Web 前端和手册。保留多字段筛选、干扰项原因多词、连续定位、新建型号按品类选品牌与弹窗调整。仅本次获准在后端代码、测试及输入一致，前端全量与隔离验收通过时复用生产全量报告。报告含 72 项已知失败和 6 项错误。核对脚本对照后端清单和原提交中 backend、sql、sample_data、全量入口共 446 个文件。

[验收用例](../review-selection-20261220/测试用例.md) · [复跑说明](../review-selection-20261220/README.md) · [本机发布证据](../../outputs/review-selection-release-20261220/上线核验.md)

使用正式候选树，QA_OUTPUT_DIR 指到独立证据目录，QA_SOURCE_ROOT 指到当前根目录，QA_DIST 指向证据目录下 dist，QA_NODE 和 QA_PYTHON 使用 Node 20 和项目 Python 环境的绝对路径。按复跑说明执行前端全量、类型检查、构建、手册检查、selection、browser、batch、related、position 五组隔离验收。本次只替换后端测试步骤，执行 check-backend.py，引用同级 review-fields-release-20261220/retest 的真实 XML 及日志。提交前校验变更清单和文件摘要，再运行 verify-release.py 核对下载、数据库、轨迹与构建并封装静态资源。

发布只适用于固定基准，不能在新基准上直接重跑。普通快进推送后，publish.py 核实远端版本，服务器拉取该提交，用提交内的 deploy.sh 在共享发布锁下校验原版本和服务镜像，仅重建前端。核对配置摘要与 Nginx 内容，公网只读核验登录、资源和匿名权限，锁内验证失败恢复原前端镜像。没有生产业务数据写入、数据库迁移或重启 API 和清洗进程的步骤。
