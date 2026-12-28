# 月度任务待补属性导出回归

在项目根目录运行。使用项目后端虚拟环境、前端现有依赖、Node、Playwright 和本机 Chrome。可用 QA_NODE、QA_PLAYWRIGHT、QA_CHROME 和 QA_BCRYPT4 覆盖本机依赖路径。脚本只监听回环地址，主用例和原完成条件套件分别使用端口 8375、8376，历史及分发回归使用 8365、8367。

```sh
D=docs/export-attrs-20261228
O="$PWD/outputs/export-attrs-20261228"
mkdir -p "$O"
node frontend/scripts/sync-manual.mjs --check
node frontend/src/pages/Match/index.export-completion.test.cjs
node frontend/src/pages/Manual/index.export-attrs.test.cjs
bash docs/export-history-20261224/frontend.sh > "$O/frontend.log" 2>&1
export O
bash docs/export-attrs-release-20261228/focused.sh > "$O/focused.log" 2>&1
backend/.venv/bin/python "$D/rerun.py"
```

单独运行本次浏览器流程可用 `backend/.venv/bin/python docs/export-attrs-20261228/rerun.py build attrs`。构建后可分别追加 attrs、completion、history、dispatch 中的一个或多个参数。每次重新运行会重建隔离数据库并覆盖同名证据。复用项目已有的独立环境，旧完成条件套件不再把单月待补作为阻塞项，并使用新的手册搜索标题。此次专用套件另验待补、权限、补完、发布和历史下载。其余两个套件仅重定向构建和输出路径。

上线前的基线、候选版全量回归、专项验证与发布方法见[独立发布说明](../export-attrs-release-20261228/README.md)。[测试用例](测试用例.md)中的周次和月份以当前清洗任务为准。建议用独立证据目录运行其他版本，避免覆盖已有截图与轨迹。
