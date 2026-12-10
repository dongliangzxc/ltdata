# TK可复跑验收

完整用例见 [TK数据上传映射测试](../TK数据上传映射测试-20261210.md)。停止8049隔离预览后，从项目根运行：

`TK_SAMPLE=/完整路径/商品搜索_TT销量榜_202607-马来西亚.xlsx backend/.venv/bin/python docs/tiktok-mapping-acceptance-20261210/rerun.py`

脚本使用当前前端构建、真实后端、全新SQLite主/分析库和上传/导出目录，生成2条合成TK和七平台回归CSV、操作原始XLSX、执行分发/清洗/URL复核/发布/导出及质量/权限/手册检查，然后核对源单元格、实际SQL、Excel及下载手册。测试账号仅在临时库创建。原文件不入Git，不写正式业务库。

本机Node20、Playwright、Chrome路径在脚本中明示；换环境时调整工具路径。SQLite进度元数据同事务、测试密码PBKDF2、同步清洗、停用LLM/翻译/统计预热，与生产差异不得隐藏。另有MySQL8严格模式真实HTTP演练脚本，使用独立内网、临时MySQL和QA镜像，不加载生产RDS配置。

完整证据保存在本机outputs/tiktok-mapping-20261210和outputs/tiktok-release-20261210；正式截图/下载及令牌不纳入Git。

正式只读复跑：`QA_RELEASE_DIR=outputs/tiktok-release-20261210 node docs/tiktok-mapping-acceptance-20261210/production-browser.cjs`。需要本机SSH部署权限与已有发布前模板快照；动态令牌仅在内存，不保存正式trace或HAR，所有业务写请求均阻止。
