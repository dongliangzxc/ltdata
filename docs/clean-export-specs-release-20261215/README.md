# 智能门锁清洗导出五列空值发布

用户在获知已有全量回归失败后明确要求「上线」。发布范围仅smart_lock五组历史属性名兼容及手册。无新增失败且原有失败完整规范化原因一致、本次专项和完整前端通过、真实隔离浏览器通过，作为本次已授权发布的检查标准；不声称全量全绿。

从正式1fc06a7及实际API100个模块建立独立候选。Docker镜像只替换exporter.py，其他99模块逐份哈希保持。前端从最新正式Git生成，只增加兼容说明和手册回归。worker保持原容器和镜像，不做迁移或改业务机型/属性。部署前检查活动任务、配置指纹和原镜像，持全局发布锁；原镜像保留，未通过正式验收时自动回退API和前端。

## 复跑

- `run-full-tests.py <精确backend目录> <JUnit路径>`：新临时SQLite及文件目录，执行完整后端；精确目录的父目录需能访问同一版本sample_data/docs/scripts/frontend。
- `QA_RELEASE_DIR=<输出目录> python compare-tests.py`：检查所有失败标识及完整规范化原因，无新增失败和原因变化才通过。
- 用例、真实隔离服务与浏览器详见 `docs/clean-export-specs-acceptance-20261215/`。支持QA_BACKEND、QA_OUTPUT_DIR、QA_PORT、QA_DIST、QA_PYTHON；fixture已纳入Git，不依赖正式业务快照。
- `production-browser.cjs`支持QA_EXISTING_EXPORT_ID复用已生成任务，通过导出历史再次实际下载；行数按已处理工作表核对，排除/忽略/过滤另列。`verify-production-data.py <导出ID>`在正式容器只读核对任务474全量39列，与数据库独立比较。
- `production-browser.cjs`使用内存短期token，正式只允许为任务474创建一次导出，其余业务写入拦截。实际下载校验五列、匹配结果原格式、上线手册及公网静态资源；不保存正式HAR/trace或token。

## 部署与回退

所有业务代码先本地完成、测试、提交、推送GitHub；服务器从Git拉取已提交版本，通过build-images.sh构建，再执行deploy.sh。本机GitHub SSH凭证不可用时可用Git bundle将本地提交传入服务器临时bare仓库，用服务器已有GitHub凭证推送，随后正式仓库仍从GitHub拉取，禁止服务器编辑业务代码。

服务器发布目录`/tmp/luotu-clean-export-specs-release-20261215`。部署脚本持锁输出RELEASE_LOCK_HELD_AWAITING_VERIFICATION后执行正式验收与数据核对；发送VERIFIED才释放锁。EOF/断线或校验失败自动回退镜像。手工回退执行该目录source/docs/clean-export-specs-release-20261215/rollback.sh，需先持同一全局发布锁；所有权检查避免覆盖其他发布。回退不改数据库、不回写业务数据。

原已生成的文件内容不会变化，需重新导出。截图匹配结果页的下载格式原本不含机型规格列；本次保留该格式，完整规格从任务详情导出或成品管理数据导出获取。
