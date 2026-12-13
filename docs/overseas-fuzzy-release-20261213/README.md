# 海外价格、销额模糊匹配发布

用户明确授权上线，并已知开发全量存在基线失败；沿用已确认的“完整复跑、无新增失败”发布门槛例外，不把既有失败说成通过。

本次从正式e2476ec建立独立Git工作树。97个正式运行Python模块与该Git版本逐字一致。仅修改三个后端模块（海外金额归一化、亚马逊完整表头签名、补充数据模板适配）、前端模板适配和手册；不带入原工作区其他在途变更。保留其他平台、重复列人工选择、质量提醒和原币数值规则。无数据库迁移；API/前端切换，worker保持。

## 用例和证据

[用例与影响范围](../overseas-fuzzy-acceptance-20261213/用例与影响范围.md)适用。开发阶段报告与正式精确候选分开保存，发布证据固定在本机 `/Users/linli04/Downloads/luotu/outputs/overseas-fuzzy-release-20261213`：全量基线/候选JUnit、逐项对比、前端91脚本、类型构建、isolated真实浏览器20组及SQL/Excel/手册、正式浏览器、MySQL和切换前后采样。

隔离使用独立SQLite主库/分析库、临时账号/文件目录及真实应用；关闭翻译/LLM/后台清洗worker，进度写入采用SQLite测试事务替代；补充数据走既有同步分支。真实MySQL验证使用内部网络独立临时8.0.36数据库、真实HTTP上传/验证/异步入库和SQL核对，不接生产RDS。生产验收仅GET及临时目录纯解析，不上传测试商品，不写业务记录，不保存正式token/trace/HAR。

## 复跑

在该发布工作树根目录执行（QA_RELEASE_DIR为绝对证据目录）：

```sh
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$QA_RELEASE_DIR/candidate-full.xml"
QA_OUTPUT_DIR="$QA_RELEASE_DIR" node docs/overseas-fuzzy-acceptance-20261213/run-frontend.cjs
QA_OUTPUT_DIR="$QA_RELEASE_DIR/isolated" backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/rerun.py
QA_RELEASE_DIR="$QA_RELEASE_DIR" backend/.venv/bin/python docs/overseas-fuzzy-release-20261213/compare-tests.py
```

基线副本包含同一正式源码及测试，仅未应用本次业务改动，新增30项不放入基线原有测试。不能仅凭本次用例通过表述为全量通过。正式6组只读检查：上传入口/历史/模板、镜像纯解析两平台/两格式及10种平台边界、手册正文搜索/实际下载和旧汇率排序章节、关联4接口、普通/匿名权限、零写入/页面异常/API500审计。

## 部署与回退

所有业务改动先本地完成和测试、Git提交推送；服务器只拉取已提交代码。deploy.sh获取全局发布锁，核对基底Git及三容器镜像，从原API镜像构建仅含三模块差量的精确镜像，从已验收前端产物构建静态镜像。完整97模块及静态资源清单必须相等；纯解析和独立MySQL通过后，检查在途任务、p91及环境/挂载/命令，再切换API和前端，worker不变。采样包含价格、销量、销额、分发及映射哈希，不代表全库逐字节比对。

失败自动恢复旧镜像。服务器回退脚本在 `/tmp/luotu-overseas-fuzzy-release-20261213/source/docs/overseas-fuzzy-release-20261213/rollback.sh`。不降级数据库，不删除上传引用。不覆盖或清理既有旧running记录。

最终上线结论以该目录最终核验与正式浏览器结果为准；未完成不称已上线。
