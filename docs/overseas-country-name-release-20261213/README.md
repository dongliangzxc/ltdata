# 海外清洗国家中文显示发布

仅发布清洗/复核的国家中文名称、国家选项读取及对应手册和测试。所有内置国家和启用国家中文配置生效，未知码保留，空详情显示“-”。不改后端代码、数据库和worker，不夹带月度汇率、最近选型、干扰项布局、检索计数等工作区功能。

准备期间规格排序正式发布发生回退、修复和重新完成。曾准备467cdad基线候选，但该候选不发布；最终使用正式e58c331（含检索计数刷新）独立工作树，保留规格排序及已上线自动保存、默认补属性。后端以最终运行镜像92个模块逐项哈希一致的副本进行全量和真实隔离验收。原工作区保持原样，未将其他未提交改动带入发布。

精确候选在临时SQLite库、目录和PBKDF2账号中使用真实API进行Playwright验收；参见 ../overseas-country-name-acceptance-20261212/用例与影响范围.md。SQL检查比较30条原始数据、清洗结果、国家/汇率、过滤及最终匹配状态。旧的跨品类单条详情可读仍按partial报告。正式production-browser.cjs只用已有账号、GET和下载，阻断其他请求，不保存token、trace或HAR；真正忽略/恢复在隔离库执行。

本次收到用户知悉既有测试失败后的明确上线授权。提交前仍完整执行前后端和类型/构建，并逐项对比既有后端失败；存在存量失败不等于全量全绿，新增失败必须为0。输出在本机outputs/overseas-country-name-release-20261213/after-spec，早于正式排序完成的候选记录不作为最终发布依据。

部署必须本地提交推送，服务器获取已提交的发布分支，再从该提交检出独立source工作树并逐项比对前端源码及构建文件。只继承当前正式前端镜像替换静态文件，持有发布锁并检查旧镜像、运行模块和数据库版本，保持API/worker容器及镜像。健康失败自动回退；公网哈希及真实正式页面验收失败时人工执行rollback.sh。正式数据库不写入。

本地复跑：设置QA_OUTPUT_DIR、QA_BACKEND_ROOT指向已经只读提取和哈希核对的正式运行源码，QA_DIST指向本工作树frontend/dist，运行 ../overseas-country-name-acceptance-20261212/server.py（QA_PORT=18175），再运行该目录browser.cjs及check-data.py。全量测试脚本参照原目录run-full-tests.py，在相同版本运行源码、测试和sql/sample_data资源上运行。

正式复跑：QA_RELEASE_DIR指定本机证据绝对目录，运行production-browser.cjs和verify-assets.py。实际版本、哈希、逐项结果和上线结论见 ../overseas-country-name-release-20261213.md。共享手册源、生成文档和真实下载逐字核对。

完整自动化复跑使用本目录run-tests.py：QA_SOURCE_ROOT为候选工作树，QA_BACKEND为正式源码及测试副本，QA_OUTPUT_DIR为绝对证据目录，分别加--frontend或--full。该副本父目录需包含同版本sample_data、sql。compare-tests.py接收正式基线JUnit、候选JUnit和结果JSON路径，拒绝新增失败。
