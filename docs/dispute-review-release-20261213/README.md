# 争议复核独立发布（2026-12-13）

用户在获知开发验收、全量未全绿与线上争议0条后明确要求“那上线吧”。以正式0d4472a为基底并合并9b51127连续位置修复、80a7deb检索及1d91c9d Amazon导入修复，只发布暂存争议入口、原因展示、保存时序保护、API原因类型/空白/500字校验及相应手册和测试。保留已上线功能，不纳入原工作区其他在途开发。

完整执行精确运行基底与候选后端回归，逐项比较既有失败名称和消息，新增失败必须为0；前端完整测试、类型、构建及真实隔离页面/API/SQL/下载全部验证。沿用用户已知现存失败后的明确发布授权，不声称全仓库全绿。

所有代码必须本地提交推送，再由服务器拉取已提交版本；前端及API镜像切换，无迁移，worker不更新。原matcher等运行差异保留，候选镜像全部Python源码与验收清单逐项一致；环境、挂载和启动命令保持一致。保留旧镜像和rollback.sh，正式浏览器只读，不造争议样本、不修改正式商品，正式token仅在内存且不保存trace/HAR。

开发用例见 ../dispute-review-acceptance-20261213/测试用例.md；精确发布隔离入口仍为该目录rerun.py，QA_BACKEND_ROOT必须指向与候选镜像相同的后端副本。QA_SOURCE_ROOT指向本工作树，QA_OUTPUT_DIR指向独立证据目录。

完整发布证据固定于 /Users/linli04/Downloads/luotu/outputs/dispute-review-release-20261213，当前状态与上线结果见 ../dispute-review-release-20261213.md。


最终状态：b6122af已上线，24组隔离、严格MySQL及7组正式只读检查通过。正式token仅内存；P03唯一PUT在浏览器路由内abort，勿移除写请求拦截。正式0条争议，P04保留原有空队列自动切换预期，并用已绑定型号记录验证入口；成功写链路只在隔离执行。

在本工作树使用 Node20、现有Playwright/Chrome，以已存证据目录运行正式复核：

```sh
QA_RELEASE_DIR=/Users/linli04/Downloads/luotu/outputs/dispute-review-release-20261213 /Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node docs/dispute-review-release-20261213/production-browser.cjs
QA_RELEASE_DIR=/Users/linli04/Downloads/luotu/outputs/dispute-review-release-20261213 backend/.venv/bin/python docs/dispute-review-release-20261213/final-check.py
```

脚本会访问已授权正式服务并依赖本次发布前快照；当前并发业务变化可能令一致性断言失败，应调查差异，不应回写或修改快照来强行通过。复跑请先归档原有结果，避免覆盖证据。正式既有样本成功修改、正式争议详情、压力及智能后台未覆盖；具体范围及失败见发布记录。
