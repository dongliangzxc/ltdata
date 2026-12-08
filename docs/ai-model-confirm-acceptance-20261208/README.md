# 模型确认验收脚本

这些脚本与业务测试随功能保存，源证据目录为 outputs/ai-model-confirm-20261207。完整用例、环境差异、结果及未覆盖项见 ../ai-model-confirm-20261208.md。此处仅含临时样本与摘要，没有正式账号或API Key；真实Key只从Git忽略的backend/.env读取。

在全新隔离环境按 preview-server.py → browser.cjs → seed-supplement.py → browser-supplement.cjs → permission-server.py → browser-permissions.cjs 顺序运行；同目录会生成环境与证据文件。真实模型步骤会消耗额度。permission-server.py复用前一步的隔离库，默认不发起模型请求。先从仓库根目录构建当前frontend。Node/Chrome运行时路径可按本机安装位置调整。

已有17组通过摘要保留供审阅；在新环境运行时会更新同名结果。大型轨迹/截图/Excel样本保存在本机outputs证据目录，没有提交正式数据。


## 正式发布补充验收

production-browser.cjs为正式只读8组脚本，production-state.py为只读采样清单，mysql-smoke.py为独立MySQL写入回归。正式浏览器会使用已授权服务器现有账号临时令牌，并仅允许一次固定编码句POST诊断，禁止商品判断/发布写请求；不要在无授权服务器运行。先通过SSH在API容器执行production-state.py，将结果写入outputs/ai-model-confirm-release-20261208/production-before.json，再从仓库根目录用本机Node运行production-browser.cjs。浏览器运行时路径可按本机调整，QA_RELEASE_DIR可指定独立证据目录。QA_PRODUCTION_FROM支持跳过已通过步骤，需保留此前结果；续跑不能重复调用已通过的01步骤。不得记录令牌、密钥或正式内容trace。

mysql-smoke.py仅用于具备项目依赖的临时MySQL环境：DATABASE_URL和ANALYTICS_DATABASE_URL必须显式指向隔离库（脚本强制校验主机luotu-ai-confirm-mysql-20261208及库名ai_confirm_qa），不可指向RDS；上游判断为受控响应，真实Go证明来自隔离浏览器及正式固定句。执行7组严格模式回归后删除临时容器/网络。脱敏结果保留production-browser-results.json、mysql-smoke.json、public-assets.json和final-record-test-comparison.json。17组隔离正例及8组正式检查均通过；全量既有80失败/6错误未新增，不是全量全绿。
