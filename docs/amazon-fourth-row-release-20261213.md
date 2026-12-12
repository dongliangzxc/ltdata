# 海外亚马逊第4行表头发布（2026-12-13）

用户明确要求其他平台不受影响，并在获知既有全量回归失败后授权“上线吧”。本次基于当前正式版本独立发布，只包含亚马逊解析、质量提示、相应手册和可复跑测试；按已确认的完整复跑、基线无新增失败标准执行，不将既有失败记为通过。

新增规则已按平台收紧：文件名按独立token唯一识别为amazon/amz/亚马逊时才启用第4行完整核心字段识别；前三行可为空白、标题、汇总或说明，从原第5行读取明细。保留亚马逊首行文件与产品看板前20行兼容。其他平台、未知平台、平台歧义文件保留原解析路径，包括原active工作表和CSV进度估算；新增36项隔离边界用例及真实页面/API验证，不仅依赖字段签名避免误触发。

最初提取正式93模块并执行完整检查点，随后保留同期正式检索发布，当前基底94模块、候选95模块。相对最终正式基底仅upload.py、excel_parser.py和新增sales_workbook.py形成差量，其余运行代码（含正式matcher）保留。API和前端需切换，worker不更新，无数据库迁移。正式p89、环境变量指纹、挂载、启动命令、进行中任务和声明范围数据采样在切换前后核对，保留原镜像及回退脚本。

准备中先保留正式定位修复9b51127，随后保留同期检索更新至80a7deb。正式运行代码新增match_api、rules_api和review_search三个上游差量，当前正式94模块、亚马逊候选95模块，自己的解析三模块不变。对上游模块关联的30个测试文件补跑722项；前端全量84文件、类型/构建及16组隔离浏览器重新执行后才发布。

专项97项通过；包含三格式、UTF8/GBK、空白/换行前缀、原行号、空/重复列、长商品说明、旧首行、产品看板维度和位置边界，以及十种非Amazon/未知/歧义组合。隔离使用当前前端构建、真实后端API、独立SQLite主/分析库和文件目录、临时测试账号；PBKDF2、进度同事务、同步清洗，关闭LLM/翻译/预热为测试环境替代。真正上传、取消/接受异常、重复、月周隔离、八平台旧格式、分发清洗补充和权限均在隔离环境实际操作；独立逐条核对1742条原报告和三格式新增记录、原文件下载及手册下载。

正式验收不上传测试文件或写商品记录：检查上传页面/历史/模板、关联只读接口、受限/匿名权限、手册搜索/正文/实际下载及既有汇率/排序章节，核对公网资源和运行模块。另在正式容器临时目录执行三格式/十种平台的纯解析探针，无正式上传目录、业务数据库或商品写入。正式不保存token、trace/HAR；这不替代隔离写入验收。

[发布脚本说明](amazon-fourth-row-release-20261213/README.md) · [用例与影响范围](amazon-fourth-row-acceptance-20261213/用例与影响范围.md)。证据保存于本机`outputs/amazon-fourth-row-release-20261213`。最终上线状态和实际测试结果在完成后补记；尚未完成前不称已上线。

## 提交前实际验证

专项97项通过，平台隔离新增36例均通过。初始精确候选后端全量2088项：1997通过、75失败、6错误、1跳过、7预期失败、2意外通过。合入正式检索更新后，对30个关联测试文件重跑722项：694通过、21既有失败、6既有错误、1跳过；新增118条检索用例全部通过。按唯一用例ID覆盖合并成2206项集合：2115通过、75既有失败、6既有错误、1跳过、7预期失败、2意外通过。这是完整检查点加受影响模块重跑，不表述为最终95模块一次性全量执行。

80个既有失败/错误用精确基线重放；另外下载用例单独运行时两侧通过、完整模块收集条件下两侧均404，已保存相同收集顺序的复现。最终81项同名、同类型、同消息，新增或变更失败0。初始基线全量诊断因资源压力停止，以精确失败复现为准，不声称基线全绿。最终84个前端测试脚本全部通过，类型和生产构建通过；保留既有大包及静态/动态导入提示。

[完整检查点](../outputs/amazon-fourth-row-release-20261213/backend-candidate.log) · [原JUnit](../outputs/amazon-fourth-row-release-20261213/backend-candidate.xml) · [上游关联重跑](../outputs/amazon-fourth-row-release-20261213/merge-related.log) · [合并集合](../outputs/amazon-fourth-row-release-20261213/backend-final.xml) · [最终失败对比](../outputs/amazon-fourth-row-release-20261213/final-test-comparison.json) · [同消息对比](../outputs/amazon-fourth-row-release-20261213/test-comparison.json) · [前端](../outputs/amazon-fourth-row-release-20261213/frontend-merged.log) · [类型](../outputs/amazon-fourth-row-release-20261213/typecheck-merged.log) · [构建](../outputs/amazon-fourth-row-release-20261213/build-merged.log)。

隔离重跑中一次受本机高负载影响发生启动等待超时，后续扩大就绪等待，并允许核对输入和产物哈希后复用已完成构建。这只调整验收脚本，没有修改业务超时或结果断言。失败和中断尝试保存在outputs，最终证据以isolated-release为准。

## 最终隔离验收

最终95模块精确候选、最新正式前端加本次手册/提示构建，16组Playwright全部通过，页面异常和API500均为0；独立SQL逐条核对1742条原报告及xlsx/xls/csv三条合成商品，原文件哈希和手册真实下载均一致。真实执行八平台旧格式入库、原行号、取消/接受异常、重复、月周隔离、分发→清洗→标准模板补充、权限以及十种非Amazon/未知/歧义平台禁止跳行。源报告129条销量、471条销额沿用既有异常留空，不换算、不补算；临时分发规则命中1548/1742，其余194未命中不属于导入丢行。原宽表直接补充沿用既有422，本次未扩展该入口。

[16组结果](../outputs/amazon-fourth-row-release-20261213/isolated-release/browser-results.json) · [运行日志](../outputs/amazon-fourth-row-release-20261213/browser-release.log) · [SQL与下载](../outputs/amazon-fourth-row-release-20261213/isolated-release/data-evidence.json) · [轨迹](../outputs/amazon-fourth-row-release-20261213/isolated-release/trace.zip)。

未覆盖正式商品写入、生产MySQL并发/压力以及后续人工复核→发布→分析统计全链路页面；自动化既有失败如上，不将专项或页面验收通过表述为全量全绿。部署使用全局锁串行，发布前再次核对最新正式Git、API/前端/worker镜像和所有运行模块，避免覆盖同期发布。

首次镜像构建在正式切换前被产物核对拦截：继承正式前端镜像后COPY新文件会保留旧哈希资源，完整文件清单不一致。已修正为先清空镜像内静态目录再复制已验收产物；业务代码、前端源码/产物和测试断言未变，正式API/前端仍为此前镜像，未执行迁移或回退。保留首次deploy.log，后续镜像必须逐项匹配后才切换。

## 实际上线完成

已上线：[数据上传](https://data.runtotech.com/upload)、[使用手册](https://data.runtotech.com/manual)。功能提交0fef313、静态目录打包修正1d91c9d已推送，服务器拉取已提交代码后部署。API镜像dbb2d1183939、前端5ed0f6020cdb运行正常，API健康，重启计数0；原worker容器及76274db2dd6a镜像保持。p89不变，无数据库迁移，未回退。

正式6组最终检查通过：管理员上传页面/模板/历史、正式镜像纯解析3格式和10种平台边界、手册正文搜索及完整下载与生成版逐字一致（保留汇率和规格排序章节）、4个关联只读接口、普通账号上传页按既有管理员规则拒绝而原数据管理只读接口200、匿名401，以及零业务写入/页面异常/API500审计。95个运行模块、204份声明源码输入、6份公网静态资源逐项匹配已验收版本。站内共享源、生成手册和实际下载一致，手册已上线。

正式环境没有不带data_management权限的现有活跃账号，因此未在正式验证该类账号的后台403，隔离账号的模板/确认403及拒绝无写入已经通过。初轮正式脚本选账号条件与现有角色不符、次轮误将普通账号视为可打开管理员上传页，已按原有权限规则修正验收脚本，权限业务代码未改；失败尝试保留。最初公网抓取发生一次TLS握手超时，使用有界重试后6份资源全部匹配；未放宽哈希或证书检查。

正式浏览器未上传测试文件、创建账号、修改权限或写入商品；纯解析探针仅使用临时合成文件，未写业务库或正式上传目录。数据库版本、声明范围表计数/最大ID、进行中ID、字段内容/排序、旧汇率和国家哈希、月度汇率条数在切换后及浏览器后相同。这是限定采样，不能代表全库逐字节比对。

已保留旧API/前端镜像标签ltdata-backend:before-amazon-fourth-row-20261213和ltdata-frontend:before-amazon-fourth-row-20261213；回退入口为服务器/tmp/luotu-amazon-fourth-row-release-20261213/source/docs/amazon-fourth-row-release-20261213/rollback.sh。全局发布锁已在核验后释放。

[最终核验](../outputs/amazon-fourth-row-release-20261213/final-verification.json) · [正式逐项结果](../outputs/amazon-fourth-row-release-20261213/production-browser-results.json) · [正式解析探针](../outputs/amazon-fourth-row-release-20261213/production-parser-smoke.json) · [线上手册](../outputs/amazon-fourth-row-release-20261213/production-manual.md) · [公网资源](../outputs/amazon-fourth-row-release-20261213/public-assets.json) · [切换日志](../outputs/amazon-fourth-row-release-20261213/deploy.log) · [首次打包拦截](../outputs/amazon-fourth-row-release-20261213/deploy-attempt-1.log) · [正式后采样](../outputs/amazon-fourth-row-release-20261213/data-after-browser.json)。正式token、trace及HAR未保存。
