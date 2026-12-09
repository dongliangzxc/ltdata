# 海外上传映射可复跑验收

本次及关联用例见 [测试说明](../海外数据上传映射测试-20261209.md)。原隔离验收18组通过，已验收的本地90个Python模块与正式运行基底构造的精确候选逐项一致。完整截图、轨迹、下载及日志在本机outputs/overseas-mapping-20261209与outputs/overseas-release-20261209。此目录仅包含临时测试账号与独立测试数据，无正式令牌或商品。

停止8039隔离预览后，在项目根运行 `backend/.venv/bin/python docs/overseas-mapping-acceptance-20261209/rerun.py`，自动构建、启动独立主库/分析库、操作真实页面与接口、核对SQL和下载并关闭服务器。该目录环境及证据文件会在复跑时更新。

本地需Node20、Playwright和Chrome，路径与本机已有环境一致；详见脚本。生产验收另用只读脚本，禁止向正式数据上传测试样本。

正式只读复跑：`QA_RELEASE_DIR=outputs/overseas-release-20261209 node docs/overseas-mapping-acceptance-20261209/production-browser.cjs`。需本机SSH部署权限和既有data-before-switch.json；令牌仅在内存使用，不保存正式trace/HAR，所有业务写请求均被阻止。静态资源核对脚本需要对应目录frontend-manifest.json。
