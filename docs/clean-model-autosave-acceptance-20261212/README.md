# 清洗补机型自动保存验收

在仓库根目录运行：

```sh
python3 docs/clean-model-autosave-acceptance-20261212/rerun.py
node frontend/src/pages/Match/index.model-autosave.test.cjs
node frontend/scripts/sync-manual.mjs --check
backend/.venv/bin/python docs/clean-model-autosave-acceptance-20261212/run-tests.py --frontend
backend/.venv/bin/python docs/clean-model-autosave-acceptance-20261212/run-tests.py
# 可选全量（既有失败见验收结果）
backend/.venv/bin/python docs/clean-model-autosave-acceptance-20261212/run-tests.py --full
```

`rerun.py` 使用当前源代码类型检查/生产构建，启动真实FastAPI和独立SQLite主库/分析库，Playwright真实登录操作、请求接口、下载手册，再独立SQL核查，最后停止服务。不连接正式库，不模拟业务接口。默认8093端口；可用 QA_PORT、QA_NODE、QA_PLAYWRIGHT、QA_CHROME、QA_OUTPUT_DIR 调整运行环境。测试账号凭据仅用于脚本生成的临时环境。PBKDF2替代正式密码哈希；关闭LLM、翻译、后台清洗和统计预热；正式MySQL与SQLite差异如实记录。

用例及范围见[测试用例](测试用例.md)，结论见[验收结果](验收结果.md)。完整日志、截图、轨迹、下载样本、改前回调失败证据和数据库环境索引保存在 `outputs/clean-model-autosave-20261212/`。目录含临时数据，不作为正式业务输入。

验收支持 `QA_SOURCE_ROOT` 指向固定源码快照，`QA_REUSE_BUILD=1` 可在确认源码未变化时复用该快照已完成的生产构建。本次因同一工作区存在并行开发，用 `outputs/clean-model-autosave-20261212/source-snapshot/source-hashes.json` 标识实际浏览器及最终关联自动化验收源码；不得将早期后端快照的差异直接归因于本次按钮恢复。
