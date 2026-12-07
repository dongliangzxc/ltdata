# 模型确认验收脚本

这些脚本与业务测试随功能保存，源证据目录为 outputs/ai-model-confirm-20261207。完整用例、环境差异、结果及未覆盖项见 ../ai-model-confirm-20261208.md。此处仅含临时样本与摘要，没有正式账号或API Key；真实Key只从Git忽略的backend/.env读取。

在全新隔离环境按 preview-server.py → browser.cjs → seed-supplement.py → browser-supplement.cjs → permission-server.py → browser-permissions.cjs 顺序运行；同目录会生成环境与证据文件。真实模型步骤会消耗额度。permission-server.py复用前一步的隔离库，默认不发起模型请求。先从仓库根目录构建当前frontend。Node/Chrome运行时路径可按本机安装位置调整。

已有17组通过摘要保留供审阅；在新环境运行时会更新同名结果。大型轨迹/截图/Excel样本保存在本机outputs证据目录，没有提交正式数据。
