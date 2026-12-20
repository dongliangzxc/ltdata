# 新建型号的品牌品类筛选

[测试用例与影响分析](测试用例.md) · [验收结果](验收结果.md)

在仓库根目录使用项目虚拟环境、Node 20、已安装的前端依赖、Playwright 和 Chrome。以下命令使用新目录，保留原始证据。

```sh
export PATH="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin:$PATH"
export QA_OUTPUT_DIR="$PWD/outputs/model-brand-category-20261220/recheck-$(date +%Y%m%d-%H%M%S)"
D=docs/model-brand-category-20261220
bash "$D/build.sh"
bash "$D/tests.sh" frontend
bash "$D/tests.sh" backend
backend/.venv/bin/python "$D/browser.py"
```

构建命令包含站内手册同步检查、类型检查、Vite 构建。后端命令在临时数据库执行关联测试并保留 JUnit 文件，有失败时返回非零。首次基线在修改前用同一脚本传入 baseline 运行。比较时将该次的 baseline.xml 复制到新目录，再用 `backend/.venv/bin/python "$D/compare.py"` 逐项核对。不要用改后代码重新生成改前基线。

浏览器脚本复用 create-model-layout-acceptance-20261214 的隔离服务和临时账号，启动前检查端口占用。QA_PORT 默认 8169，QA_CHROME 和 QA_PLAYWRIGHT 可指定浏览器可执行文件和 Playwright 模块。脚本只使用回环地址。模拟旧请求延迟及一次网络中断时只控制请求放行及中止，接口结果均来自真实服务。完成后停止服务。临时数据库和登录轨迹仅供本地核验。

若要手动检查，完成构建后运行 `backend/.venv/bin/python "$D/browser.py" --preview`，然后打开[本地 XR 任务](http://127.0.0.1:8169/match?job_id=5)。临时账号 audit_admin 的测试密码见复用的 [server.py](../create-model-layout-acceptance-20261214/server.py)。点「已匹配」，选商品，点「新建型号」，在品牌中输入飞利浦。Ctrl+C 停止。预览也会创建独立临时库，建议使用新证据目录。

## 正式候选复核

本次在正式版本 bf8c118 的独立工作树中发布，仅含品牌选择、测试、手册、问题记录和复核材料。开发记录中的 110 个前端文件及 323 个关联用例仅代表开发环境。发布使用另一个独立证据目录 `outputs/model-brand-category-release-20261220`。基线为正式 bf8c118 上次发布保留的完整 JUnit，后端代码、测试、SQL 和样本与该版本一致。用户明确要求仅本次允许保留原有 72 项失败及 6 项错误，逐项状态和失败原因须不变，前端和隔离验收必须全部通过。

在本次发布工作树内设置 QA_OUTPUT_DIR 为新的绝对路径，并将 bf8c118 的全量 JUnit 文件复制为该目录的 baseline.xml。依次运行上方构建、前端全量和浏览器脚本，再运行下面两条命令。pytest 有既有失败时会返回非零，保留输出并继续用第二条比较，不能忽略新失败。

```sh
backend/.venv/bin/python docs/clean-export-specs-release-20261215/run-full-tests.py backend "$QA_OUTPUT_DIR/candidate-full.xml" > "$QA_OUTPUT_DIR/candidate-full.log" 2>&1
backend/.venv/bin/python docs/model-brand-category-20261220/verify-release.py
```

复核脚本校验全部测试名称、结果、失败消息、构建文件、站内及下载手册、10 组页面与 SQL、请求品类和三份轨迹，生成待发布的前端压缩包。正式变更需明确授权。仅本次在校验通过后将已测版本快进推送到 main，再由 publish.py 检查远端提交并触发服务器 Git 拉取。服务器在发布锁内校验提交父版本、旧镜像、静态文件、配置与健康状态，仅更新 frontend。verify-brands.py 使用 MySQL 只读事务核对截图品类品牌集合与关键词，无需登录用户凭据。public.cjs 检查公网 HTTPS 页面、全部文件字节指纹、手册新内容及未登录限制。发布过程不执行正式业务写入。

若切换后校验异常或验收连接中断，deploy.sh 在退出时尝试恢复切换前镜像。旧版保留为 ltdata-frontend:before-model-brand-20261220。日后如需手动回退，先持有全局锁，核实当前 Git 及运行镜像仍属于本次发布，再将旧镜像重新标记为 ltdata-frontend:latest 并按原 compose 文件仅重建 frontend，检查 Nginx 和公网资源。不覆盖后续版本，不修改数据库。回退镜像不会倒退 Git 历史。

### 本次后端结果复用

用户明确允许核对输入完全一致后复用正式后端全量结果，先上线前端。仅此次设置 `QA_REUSE_BF8C118=1`。复用路径通过 backend-evidence.py 比较已有正式提交、原始 JUnit 指纹、445 份文件的 Git 对象及本次重跑已输出的结果标记。只记录复用核验与本轮实际进度，不生成替代性的候选 JUnit。仅当有完整的本轮结果才进行逐条失败消息比较。正式全量报告时间、范围、遗留问题见[正式基线](../review-sales-20261220/发布复核.md)。
