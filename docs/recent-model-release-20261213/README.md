# 连续补同品牌同型号发布（2026-12-13）

用户在获知开发验收及自动化未全通过后明确要求“上线吧”。从正式e2476ec建立独立工作树，合并保留准备期间新上线的c1d35f3，只发布当前任务内成功型号记忆、搜索框回填及对应手册/测试。保留现网多条件检索、即时保存、连续位置、争议、干扰项UI、国家/汇率、规格与分发功能。发布不改变后端、worker、数据库或权限。

依赖、正常/异常/边界/权限/状态/数据一致性/存量兼容及异步用例见[完整用例](../recent-model-acceptance-20261212/用例与影响范围.md)。自动化执行实际页面处理函数；17组隔离Playwright执行真实接口，独立SQLite主库/分析库与临时账号/目录，核对57条记录及URL映射、共享规格和未操作数据。SQLite、PBKDF2测试哈希、关闭后台/LLM/翻译/统计预热的差异如实保存。

完整发布前端、类型与构建必须通过。完整后端使用97个与正式运行逐项哈希匹配的模块；与上一正式完整测试的源码、迁移及资源逐项核对后，比较全部失败名称、类型及原因，新增失败必须为0。沿用用户获知既有失败后的上线授权，不把历史问题称为通过。

证据固定目录：`/Users/linli04/Downloads/luotu/outputs/recent-model-release-20261213`。以下命令在本工作树执行，`OUT`指向新证据目录：

```sh
QA_RELEASE_DIR="$OUT" python3 docs/recent-model-release-20261213/frontend-tests.py
backend/.venv/bin/python docs/recent-model-release-20261213/run-tests.py backend "$OUT/candidate-full.xml"
python3 docs/recent-model-release-20261213/compare-tests.py "$OUT" /Users/linli04/Downloads/luotu/outputs/overseas-fuzzy-release-20261213
QA_SOURCE_ROOT="$PWD" QA_OUTPUT_DIR="$OUT/isolated" QA_DIST="$OUT/ui" QA_REUSE_BUILD=1 QA_PORT=18766 python3 docs/recent-model-acceptance-20261212/rerun.py
```

发布顺序：本地测试和验收 → 提交并推送GitHub → 服务器拉取已提交源码 → 核对所有声明输入及已验收静态资源 → 继承现有前端镜像替换静态文件 → 仅切换前端 → 公网资源哈希和正式只读Playwright。共享发布锁、当前提交及三镜像检查防止覆盖其他发布；保留旧前端镜像与所有权检查回退脚本。

正式验收拦截商品保存请求探针，不写正式商品、不创建正式测试账号。真正成功保存、下一条记忆、失败重试、跨任务/品类及迟到响应已经在隔离环境完成。正式只读不能代替成功写入验收，不通过模拟成功响应伪造记忆。正式token仅在内存，不保存正式trace/HAR。

未覆盖正式新写入、多用户并发、全库逐行比较或压力。发布前后状态采样为限定表计数/ID/哈希与任务在途ID，不能称全库未变。最终实际结果见同级`../recent-model-release-20261213.md`和证据目录的`final-verification.json`；没有完成结果前不称已上线。
