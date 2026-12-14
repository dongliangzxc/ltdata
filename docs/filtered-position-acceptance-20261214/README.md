> 当前发布基底为cd2d44e，恢复立即匹配已保留；精确候选的源码、SQL预期和导出前显式处理步骤已更新。发布结果见[发布记录](../filtered-position-release-20261214.md)。下文的8dd2b44及未上线描述为原开发阶段历史。

# 干扰项恢复后连续位置验收

本次工作树：`/Users/linli04/.codex/worktrees/filtered-position-20261214/luotu`，固定Git基底`8dd2b44`。仅修改干扰项恢复后选中逻辑、请求上下文与加载状态，同步手册；没有改动后端、数据库结构或既有公共顺序函数。

在该工作树根目录运行：

```sh
node frontend/src/pages/Match/index.filtered-position.test.cjs
node frontend/src/pages/Match/index.position.test.cjs
node frontend/scripts/sync-manual.mjs --check
QA_PYTHON=/Users/linli04/Downloads/luotu/backend/.venv/bin/python \
QA_OUTPUT_DIR=/Users/linli04/Downloads/luotu/outputs/filtered-position-20261214 \
python3 docs/filtered-position-acceptance-20261214/rerun.py
QA_OUTPUT_DIR=/Users/linli04/Downloads/luotu/outputs/filtered-position-20261214 \
/Users/linli04/Downloads/luotu/backend/.venv/bin/python docs/filtered-position-acceptance-20261214/run-tests.py --frontend
QA_OUTPUT_DIR=/Users/linli04/Downloads/luotu/outputs/filtered-position-20261214 \
/Users/linli04/Downloads/luotu/backend/.venv/bin/python docs/filtered-position-acceptance-20261214/run-tests.py
```

普通独立checkout可使用自己的`backend/.venv`，不必设置QA_PYTHON。Node、Playwright和Chrome可通过QA_NODE、QA_PLAYWRIGHT、QA_CHROME设置；默认复用本机已有依赖。QA_PORT默认8127。只有确认业务源未变化时才能使用QA_REUSE_BUILD=1跳过已完成的类型检查与构建。

`rerun.py`默认以当前源做类型检查和生产构建，启动真实FastAPI与临时SQLite主库/分析库、上传/导出目录及临时测试账号，先操作18组原商品复核关联流程并核对SQL，再操作17组干扰项恢复流程及SQL/实际Excel/手册，最后停止服务。无正式库连接，无模拟业务成功。延迟场景只转发/延迟原始真实响应；刷新失败场景只中断一次列表网络，真实恢复已在后端提交。环境差异包括SQLite、PBKDF2测试哈希、关闭LLM/翻译/后台清洗及统计预热。

若要查看本地临时页面，生产构建完成后可单独启动`server.py`，入口为`http://127.0.0.1:8127/match`；任务ID、测试账号及测试数据由脚本创建，详见输出目录environment.json与server.py。自动验收完成后服务会停止，不将停止的地址说成仍可访问。不要把临时测试账号复用到正式环境。

行为对照（需先保留before-index.tsx）：

```sh
QA_OUTPUT_DIR=/Users/linli04/Downloads/luotu/outputs/filtered-position-20261214 \
node docs/filtered-position-acceptance-20261214/behavior-before-after.cjs
```

固定证据目录：`/Users/linli04/Downloads/luotu/outputs/filtered-position-20261214`。可复跑用例见[测试用例](测试用例.md)，实际结论及未覆盖见[验收结果](验收结果.md)。本次没有提交或上线。
