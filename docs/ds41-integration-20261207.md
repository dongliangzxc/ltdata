> 已由用户确认改用 OpenCode Go；本文件保留前期按量通道的历史验收。当前成功结论及复跑方法见 [Go接入验收](ds41-go-20261207.md)，不再把历史402解释为Go额度不足。

# DS4.1 接入用例与验收记录（2026-12-07）

本次提供独立后端调用层 `app.services.llm_service.chat`，固定 OpenCode 的 `deepseek-v4.1-flash` 和官方 Chat Completions 地址；管理员可查询 `/api/llm/status`，或明确发起一次 `/api/llm/check`。已配置用户提供的真实密钥，但上游返回 HTTP402（余额或额度不足），不能声称真实模型推理已联通；未上线、未提交 Git。业务用途由用户后续说明。

## 依赖与关联回归范围

| 依赖 | 直接/间接影响 | 验证方式 |
|---|---|---|
| Settings 公共配置 | API/worker 启动、默认关闭、环境变量解析、密钥表示 | 配置上下限和默认值、全量后端、当前构建的真实后端启动 |
| main 路由注册、鉴权中间件、require_admin | 新诊断接口、管理员/普通/停用/不存在/匿名账号，原目录权限 | 新接口真实中间件自动测试；Playwright 实际登录和请求、既有品类及用户管理权限回归 |
| 独立 llm_service | 输入校验、请求体/模型/固定地址、超时/额度/权限/错误、响应完整性 | 可复跑单元测试；无业务模块调用该服务，无 DB 依赖，不变更迁移、匹配、清洗、翻译、发布和导出逻辑 |
| 手册 content.json → 站内显示/搜索/下载及生成 Markdown | 新章节、原章节、搜索空态、全量下载 | 前端全量测试、类型检查/构建、Playwright 实际显示/搜索/下载逐字比较、1024 页面 |
| 共享配置/鉴权的间接影响 | 其他全部已有后端模块/前端页面测试 | 改动前与候选全量自动化比较；没有据此宣称所有业务页面都已做浏览器验收 |

## 可复跑用例

自动化前置条件：使用项目 backend/.venv；测试上游为受控传输替身，不产生付费调用。API 测试使用独立内存数据库、真实中间件和路由；不启动应用正式 lifespan、不连接业务数据库。浏览器前置条件：先构建当前前端，再运行本任务 preview-server.py；独立 SQLite 主库/分析库、目录和临时账号，真实业务接口，不伪造业务接口或上游成功结果。

| 编号 | 类型/前置条件 | 输入与操作 | 预期页面/接口/数据结果 | 执行证据 |
|---|---|---|---|---|
| S01 | 正常，已启用/有测试密钥 | user 中文消息，指定输出上限 | 固定官方 HTTPS、Bearer、正确型号、非流式 JSON；返回文本和合法 token 计数，不改变输入 | test_llm_service.py / targeted-tests.log |
| S02 | 状态与存量兼容 | enabled × 密钥有/无四组合 | status 准确区分配置、开关、ready；禁用或缺密钥不请求上游；旧环境默认关闭，密钥 repr 遮蔽 | 同上 |
| S03 | 上游异常 | 注入 401/403/402/429/500/400/302 | 对应安全错误及 502/503/429；不回传密钥/原错误、不自动重试、不跟随重定向 | 同上 |
| S04 | 网络异常 | 直接/包装超时、网络不可达、连接中断、不完整 HTTP 传输 | 504 或 502，安全可解释错误，无原始敏感数据 | 同上 |
| S05 | 响应边界 | 非 JSON/编码错误/非对象/无 choices/空文本/非文本/截断/异常 usage/超 2MB | invalid_response，截断不冒充成功；正常回答只保留有效 token 计数 | 同上 |
| S06 | 输入异常 | 空列表、未知 role、空白、无 user、101 条、单条/总量超 32000、额外工具字段 | 调用前拒绝，0 次上游请求 | 同上 |
| S07 | 上下限 | token 0/-1/4097/bool/小数；1/4096/默认；32000 字输入；环境配置越界 | 非法上限拒绝；合法边界发出正确请求；非法环境配置启动校验失败 | 同上 |
| S08 | 并发隔离 | 4 线程独立发起 12 个不同输入 | 每次回答只对应本次输入，不共享会话/缓存、不串值 | 同上 |
| A01 | 权限矩阵 | 匿名、全权限普通、停用管理员、不存在账号访问 GET/POST | 401/403，未触发上游；管理员状态不调用上游、不返回 Key | test_llm_api.py / targeted-tests.log |
| A02 | 诊断与错误透传 | 管理员 check 附业务消息，注入成功和错误 | 仅发送固定测试句、不发送附加业务数据；成功结构稳定、安全错误码一致 | 同上 |
| B01 | 匿名真实浏览器 | 打开登录页、请求两个诊断接口和健康接口 | 401/401/200 | browser-results.json 第 01 组 |
| B02 | 管理员真实登录，无密钥但开关已启用 | 查询 status，连续 check 两次再查询 | configured=false/ready=false；两次 503 not_configured；状态不被误改成功 | 第 02—03 组 |
| B03 | 站内手册 | 菜单进入、查看新增章节，分别搜索 DS4.1/OpenCode/not_configured；无结果恢复和旧型号管理搜索 | 配置/错误/权限说明真实显示、各关键词命中；旧内容仍可查 | 第 04—05 组及截图 |
| B04 | 下载/边界 | 搜索筛选中实际下载完整手册；1024 宽度显示 | 下载版逐字等于 docs/使用手册.md；页面不横向溢出 | 第 06—07 组、downloaded-manual.md 和截图 |
| B05 | 受限/停用账号 | 普通全权限用户、无权限用户实际登录；模型诊断、既有品类/用户接口；停用登录 | 模型均 403，既有目录权限不变；手册可见；停用登录 401 | 第 08—09 组 |
| D01 | 数据一致性 | 浏览器操作前后逐表记录行数与数据摘要（不保存明文凭据） | 主库/分析库记录一致；仅排除正常登录更新的 users.last_login_at/updated_at | verify-data.py、data-before/after.json、data-check.log |
| R01 | 关联全量 | 同一环境/依赖运行改动前快照与当前完整后端套件 | 逐项比较失败/错误集合；明确既有失败，不能称全通过 | baseline/candidate-tests.xml、regression-comparison.json |
| R02 | 关联前端 | 全部 *.test.cjs、tsc --noEmit、vite build、手册同步 --check | 前端全部通过、类型和构建通过；手册共享源/文档一致 | frontend-tests.log、typecheck.log、build.log |
| L01 | 真实模型（已配置 Key，额度不足） | 运维配置 backend/.env 的 OPENCODE_API_KEY 与 LLM_ENABLED=true 后，执行 check-live.py 或管理员 POST check | 必须真实返回有效文本才能判定联通；无凭据时 blocked，0 次上游请求 | live-result.json，当前真实调用返回上游402，未覆盖成功回答 |

异步任务状态流转、过时响应和版本冲突不适用：本次是同步无状态传输，没有数据库写回、异步任务或版本模型。并发隔离已测。业务特定提示词、商品结果写回、工具调用/流式、批处理、队列任务及真实生产 MySQL/压力并发未实现或未验收。上游错误由自动测试模拟，浏览器未将其冒充真实 OpenCode 错误验收。

## 运行方法

在仓库根目录执行：

```sh
backend/.venv/bin/python -m pytest backend/tests/test_llm_service.py backend/tests/test_llm_api.py backend/tests/test_permissions.py -q
backend/.venv/bin/python outputs/ds41-integration-20261207/run-full-tests.py
node frontend/scripts/sync-manual.mjs --check
# 前端构建使用独立运行时，避免 ChatGPT 自带签名 Node 的原生模块加载限制：
cd frontend
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/typescript/bin/tsc --noEmit
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node node_modules/vite/bin/vite.js build
cd ..
backend/.venv/bin/python outputs/ds41-integration-20261207/preview-server.py
```

另一个终端执行：

```sh
backend/.venv/bin/python outputs/ds41-integration-20261207/verify-data.py before
/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node outputs/ds41-integration-20261207/browser.cjs
backend/.venv/bin/python outputs/ds41-integration-20261207/verify-data.py after
# 配置真实 Key 后才会发出一次固定测试句的真实模型请求（可能计费）：
backend/.venv/bin/python outputs/ds41-integration-20261207/check-live.py
```

隔离页面入口 http://127.0.0.1:8051，临时账号只存在验收脚本创建的独立库中。真实数据库和正式账号凭据未用于验收；本地手册更新没有上线。

## 执行结论

- 本次及共享权限定向测试：73 项通过（含新增传输中断回归）。
- 后端全量：改动前 1621 通过；候选 1684 通过；两者均 80 失败、6 错误、1 skipped、7 xfailed、2 xpassed。新增 63 项当时全通过；随后补充的 1 项传输中断用例在定向回归通过。失败/错误的 86 个用例名称和类型完全一致，无新增失败。既有失败涉及 bcrypt 依赖不兼容、旧断言/权限或 SQLite 差异等，完整逐项保存在 XML/日志，不视作通过。
- 前端全部 66 个测试文件、类型检查、当前前端构建通过（构建仅既有大 chunk 提醒）；同步手册检查通过。
- Playwright 9 组真实页面/接口验收通过，无页面脚本异常或 HTTP 500；截图、下载文件及轨迹保存在 outputs/ds41-integration-20261207。
- 主库/分析库共 54 张表的行数及摘要一致（仅排除正常登录更新时间），具体表数量见 data-check.log。真实模型状态见 live-result.json。真实模型请求已执行，上游 HTTP402（余额或额度不足），平台返回503 quota_exhausted；成功生成回答仍未覆盖；未上线，操作手册仅本地同步。

## 提供 Key 后的补充验收

用户提供的 Key 仅保存到 Git 忽略的 backend/.env，权限 600，LLM_ENABLED=true。验收服务仅加载该 Key，主库/分析库/文件目录和账号仍隔离，不操作正式业务数据。未保存真实密钥至源码、日志、截图或轨迹。

首次请求被 Cloudflare 1010 拒绝（默认 Python 浏览器标识被封），不能把该403直接判定为密钥无效。服务改用真实 `luotu-data-platform/0.1 (OpenCode API client)` 标识，测试已断言该请求头；官方模型列表返回200并包含目标型号。实际管理员登录后发起一次固定句推理，上游返回402，平台返回503 quota_exhausted，未生成模型回答。保留 initial-live-*、provider-diagnostic.json、provider-client-diagnostic.json、live-result.json 和 live-browser-results.json，既保留初次失败，也明确最终外部阻塞。

本轮定向73项、两个手册测试、手册同步、类型和构建复验通过；初次全量失败集合对比仍为上一轮结果，本轮仅改独立 LLM 请求头及相关手册，没有再次执行无依赖的完整后端套件。缺密钥9组浏览器回归使用最新构建重跑；真实账号验收确认配置生效和真实上游402，主/分析库前后不变（排除正常登录更新时间），不将其写成模型成功联通。

处理方式：由用户在 OpenCode 工作区补足余额或恢复可用额度后，再明确发起一次 `/api/llm/check`；不会自动重试或自动充值。业务用途待用户说明，未上线。
