# 按月份保留映射的复跑入口

本次工作树：`/Users/linli04/.codex/worktrees/mapping-undated-fallback/luotu`。范围和预期见[用例与影响范围](用例与影响范围.md)，实际结果见[验收结果](验收结果.md)。开发与回归基底已更新为e2476ec；本次未部署或修改正式数据。

所有脚本仅使用临时SQLite、目录和测试账号，关闭LLM/翻译/统计预热；不能指向正式数据库。后端运行器会强制覆盖测试连接。Python依赖复用主工作区backend/.venv，Node/Chrome/Playwright复用本机现有环境。完整运行需保留sample_data等仓库测试资产，不能只复制backend后开始全量测试。

```sh
# 在本工作树执行。先选择新输出目录，不覆盖已有验收证据。
export QA_BASE_REVISION=e2476ec
export QA_RELEASE_DIR=/Users/linli04/Downloads/luotu/outputs/mapping-month-versions-rerun
backend/.venv/bin/python docs/mapping-month-versions-acceptance-20261213/snapshot-tests.py
backend/.venv/bin/python docs/mapping-month-versions-acceptance-20261213/ci.py baseline
backend/.venv/bin/python docs/mapping-month-versions-acceptance-20261213/ci.py candidate
backend/.venv/bin/python docs/mapping-month-versions-acceptance-20261213/compare.py
QA_OUTPUT_DIR="$QA_RELEASE_DIR/frontend" backend/.venv/bin/python docs/mapping-month-versions-acceptance-20261213/run-frontend.py
QA_OUTPUT_DIR="$QA_RELEASE_DIR/isolated" backend/.venv/bin/python docs/mapping-month-versions-acceptance-20261213/rerun.py
```

完整后端按稳定文件名散列分片，各用独立库，未跳过失败。ci.py保存每个pytest退出码，完整遗留失败要看compare.py的名称及消息对比，不把运行器正常结束当成全量通过。前端逐文件执行并保存每一文件结果。浏览器运行器执行类型检查、生产构建、真实页面/API、独立SQL核对和同一个真实worker的9轮任务，再次核对数据库；QA_ONLY仅适用于定向页面组复跑，不代表整套通过。

迁移p92包含SQLite真实升级/降级保护及MySQL离线DDL验证；本机无MySQL/Docker，MySQL实际演练未执行。新约束允许一个链接有多月版本，已经存在多个版本时禁止降级，避免丢数据。上线前需在独立MySQL和实际API/worker镜像演练，不能直接复用上一轮仅迁移p91的发布脚本。

本次在32cbb66基底完成一轮验收后，又合入最新远端的分发月度对比和干扰项排序/布局e2476ec，完整复验结果保存在integrated-e2476ec。

本次历史首次测试的批量候选fixture误用小数评分，合法值应为整数90；修正fixture后重跑，最初失败日志保留，见输出目录《扩展批量样例首次说明.md》。这些仅是测试数据，未更改正式候选评分规则。
