# 清洗任务新建型号默认补属性

实现、影响范围和完整前置/操作/预期见[测试用例](测试用例.md)，实际结果见[验收结果](验收结果.md)。本次没有部署。

在仓库根目录执行：

```sh
node frontend/scripts/sync-manual.mjs --check
backend/.venv/bin/python docs/clean-create-model-default-specs-acceptance-20261212/regression.py
backend/.venv/bin/python docs/clean-create-model-default-specs-acceptance-20261212/rerun.py
```

`final-backend.py`用于并行工作期间公共后端变动后，固定最新快照补跑相同11文件，保存最终结果与源码哈希。`review-regression.py`核对首次基线对比，`write-report.py`从最终证据生成报告。

`regression.py`保存前端全部测试、11个关联后端文件的结果和同源码隔离基线对比。已有失败不会伪装为通过；脚本最终检查失败集合一致且无新增，不代表后端全绿。`rerun.py`执行类型检查、构建到本次独立`outputs/clean-create-model-default-specs-20261212/dist`目录（避免其他构建干扰），启动真实后端和独立数据库，运行17组Playwright检查及SQL校验，退出时停止服务。端口8094占用时拒绝运行。

证据默认在`outputs/clean-create-model-default-specs-20261212/`：browser-results.json、data-before/after.json、data-verification.json、regression-comparison.json、*.log、*.xml、截图、trace-audit_*.zip、manual.md。QA_OUTPUT_DIR可指定其他绝对目录，QA_PORT可改端口，QA_NODE可改Node路径；Playwright和Chrome路径在browser.cjs中按本机依赖调整。QA_DIST只用于单独启动server.py时指定已有构建。

SQLite与正式MySQL差异、临时PBKDF2账号、停用外部模型及后台任务、未覆盖项已在用例和验收报告中记录；不得用正式数据库或正式账号运行本脚本。


此次执行遇到并行任务新增手册章节，保留1–13组通过结果并复用同一临时数据库，使用`resume.py`刷新构建后续跑14–17，再读取同一份原始数据基线核对。`resume-server.py`只接受本脚本生成的luotu-model-review临时库，不连接业务库；重新完整验收仍使用`rerun.py`。schema-scope.py记录最后仅CurrencyAmountsOut发生并行变化，20个相关数据类AST一致；货币业务变化不在本次回归保证内。
