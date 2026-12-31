# 显示器本地试点与回归用例

本地开发和验收由 Codex 负责。仓库为 luotu，工作分支 fix/20261231-platform-review，基线 5067526。业务复核人、上线负责人未指定。范围仅限平台本地环境，未触及小程序、官网、文章平台或线上数据库。

## 复跑环境

使用 Python 3.12 和后端测试依赖。显示器复核按标题、品牌、型号和具体规格检索，不需要额外模型或外部服务。

按工作区习惯在仓库根目录准备全新输出目录、已编译的前端和可用的 Chrome。Playwright 需在 Node 模块路径内。以下命令使用独立 SQLite、临时目录、一次性账号，关闭清洗队列、翻译和外部生成模型。

```bash
export QA_OUTPUT_DIR="$(mktemp -d)"
export QA_PORT=8321
export PY="$PWD/backend/.venv/bin/python"
node frontend/scripts/sync-manual.mjs --check
(cd frontend && ~/.local/bin/codex-heavy bash -ec '
  for f in $(find src -name "*.test.cjs" | sort); do node "$f"; done
  node_modules/.bin/tsc --noEmit
  node_modules/.bin/vite build')
(cd backend && PYTHONHASHSEED=0 ~/.local/bin/codex-heavy "$PY" ../docs/attribute-check-20261228/run-tests.py tests/ -p no:cacheprovider --disable-warnings --junitxml="$QA_OUTPUT_DIR/current.xml")
"$PY" docs/monitor-review-20261231/server.py
```

另一终端设置相同的 QA_OUTPUT_DIR、PY 和 Playwright 路径后执行以下步骤。先跑浏览器，再跑批量核对。请使用原始演示状态，重启脚本会创建全新演示库。账号文件在 environment.json 的 runtime 目录下，禁止上传账号、轨迹或导出物。

```bash
node docs/monitor-review-20261231/browser.cjs
"$PY" docs/monitor-review-20261231/evaluate.py
```

## 影响链和验收条件

| 范围与前置 | 输入和操作 | 可核对的期望 | 覆盖位置 |
|---|---|---|---|
| 任务 1，管理员有处理权限 | 打开 /match?job_id=1，查看待确认、无唯一型号及支架三行 | M27Q Pro 可以采纳，模糊标题最多三项且无采纳按钮，配件没有候选 | browser.cjs、test_monitor_assist.py |
| 任务编辑与下游属性 | 采纳、并发重复提交、撤销、重跑匹配、缺必填项 | 过期返回 409，撤销恢复，重跑保留决定，缺项转 model_pending，历史与链接不变 | browser.cjs、test_monitor_assist.py、evaluate.py |
| 历史自动复用和发布 | 同编号换型、刷新率变化、品牌改变、配件、正常沿用，核对批量与单条路径 | 有冲突的转争议并排除在发布之外，可采纳替代型号或撤销。旧任务只读查看不写入 | test_match_evidence.py、browser.cjs、evaluate.py |
| 显示器规格口径 | 在任务 1 的历史核验查看第 5、6、7 条，核对规格和采纳权限，手动转争议并撤销 | 31.5 英寸与标称 32 英寸、3840×2160 与 4K 一致。240 Hz 与 165 Hz 互斥。原生 165 Hz 可超频至 180 Hz 的记录保留匹配，仅展示提示，不能快捷采纳 | browser.cjs、test_monitor_evidence.py、test_monitor_assist.py |
| 多规格与版本 | 数字开头、颜色尾码、Pro 版本、营销词、分段值、多个刷新率及型号 | 明显换型拦截。范围不当作单值。兼容多规格不强制改变历史，另一维度明确不符仍然拦截。已在争议中的记录不能凭新提示退出争议 | test_monitor_evidence.py、test_monitor_assist.py |
| 既有模型确认接口 | 模拟 0.99 自评分但只引用品牌，或容量、版本不符 | 返回 uncertain，不提交。原正确确认、撤销、导出、发布仍可用 | test_ai_match_confirmation.py、test_match_evidence.py |
| 权限、版本及边界 | 未登录、仅平板、停用用户、禁用商品、任务运行中、型号下架、标题变更、翻页 | 401/403/404/409，越权无写入。无效页 422，超范围空页。新请求取消旧请求不误报 | test_monitor_assist.py、browser.cjs、前端 Upload 和 Match 脚本 |
| 分析库、发布与工作台 | 同编号 CN 和 DE 分别发布，重发、跨任务替换尺寸或不再有属性，中途失败 | 分市场均保留，同键仅最终一套属性，失败回滚。工作台筛选及 Excel 仅有 DE 的 30 台 | test_market_publication.py、test_publisher_batches.py、test_workbench_api.py、browser.cjs |
| 月度、对比期和模板 | 混合市场、缺销额、真实零、对账模式、导出 | 混合市场须指定；默认 CN 销量 15、销额留空、覆盖率 50%，旧口径 12000 明示对账。真实零不丢失 | test_monthly_reports.py、test_market_publication.py、evaluate.py |
| 存量与手册 | 连续升级 SQLite，以有市场数据尝试降级，网页搜索及下载手册 | ID 保留、旧市场未知、有数据时拒绝破坏性降级，下载内容与生成文档一致 | test_market_publication.py、browser.cjs、sync-manual.mjs |
| 批量验证 | 五个模拟型号，三组各 100 行，每组 10 种场景各重复 10 次，分十页读取 | 两组各 70 条明确标题，记录前三命中及错误可采纳数。历史组逐个比对 60 条冲突和 40 条发布的 ID | evaluate.py、synthetic.json |

## 设计范围

- 先按品牌、型号或别名及尺寸、分辨率、刷新率筛选，明确命中完整型号优先，再按规格相符的项数排序。最多展示三项，提交时重新计算可选范围，仍需人工确认。仅改本任务，未自动新增型号或映射。
- 上月人工编辑按原有月度和市场键查找。历史库与共享链接没有统一的国家字段，不能证明历史市场一致。多规格或品牌写法差异需要分析师核对。对已发布任务的纠正不会自动重发。
- 成品表新增国家列，需要在未来发布前单独备份并验证分析库迁移 market_scope_20261231。未知市场保留空串。存量多市场碰撞或旧规格不自动修复。出现新市场数据后禁止直接降级。未在真实 MySQL 上做 DDL、并发和容量验证。
- 生成的月报保留缺值告警与两种口径。旧模板未指定缺值策略时使用默认留空规则，对旧表应选旧口径。未引入汇率自动换算。
- 合成验证使用模板变体和固定小型号库，不可推断真实召回、误报率或工时。


## 历史核验

历史核验与推荐共用显示器规格解析。尺寸只合并列明的标称值与面板值。只有明确冲突会在重新匹配时阻止历史复用。蓝色提示保留旧状态，仍可能进入后续发布，分析师可以先转争议。存量争议需人工处理。旧的共享映射、历史库和已发布结果不因查看本页而改变。

## 发布前核对

- 经过评审后固定提交和镜像，先核对主库与分析库版本。暂停发布任务，备份分析库及主库的迁移状态，确认已有唯一键和市场字段符合迁移前提。
- 在独立 MySQL 副本验证升级、同编号跨市场写入、重发替换规格、回滚以及月报和工作台查询。升级分析库唯一键需要 DDL 权限。旧行保留未标注市场，不自动回填。
- 在维护窗口执行迁移 market_scope_20261231，再上线对应后端和前端。核对接口、下载手册和分市场对账后再恢复发布。新前端依赖新增字段与复核接口。
- 新增按市场发布的数据后，禁止直接降级或仅切旧镜像写入。若需要恢复，先停止写入，保存增量数据并核对备份恢复点，按对应版本恢复数据、迁移状态和镜像。
