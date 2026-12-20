# 新建型号弹窗调宽

[用例和影响范围](测试用例.md) · [执行记录](验收结果.md)

使用已有的 Node 20、前端依赖、后端虚拟环境、Playwright 和 Chrome，从仓库根目录执行。每轮使用新的证据目录。复用品牌品类验收的构建、回归脚本与型号布局隔离服务。构建检查手册一致性和 TypeScript，再将生产资源写入本轮 dist。两个浏览器脚本各使用独立临时库，结束时关闭服务。

```sh
export PATH="$HOME/.local/nodejs/node-v20.19.0-darwin-arm64/bin:$PATH"
export QA_OUTPUT_DIR="$PWD/outputs/create-model-resize-20261220/recheck-$(date +%Y%m%d-%H%M%S)"
export QA_PORT=8193
D=docs/create-model-resize-20261220
B=docs/model-brand-category-20261220
bash "$B/build.sh"
bash "$B/tests.sh" frontend
backend/.venv/bin/python "$D/browser.py"
bash "$B/tests.sh" backend
```

后端命令遇失败返回非零。要与本次改动前基线比较，可将原始 outputs/create-model-resize-20261220/baseline.xml 复制到新目录后执行 `backend/.venv/bin/python "$B/compare.py"`，逐项比较名称与结果。保留原始基线，勿在改动后重建。

## 本地操作入口

完成上面构建后执行 `backend/.venv/bin/python "$D/browser.py" --preview`，使用[隔离服务的临时账号](../create-model-layout-acceptance-20261214/server.py) audit_admin 登录，打开[XR 测试任务](http://127.0.0.1:8193/match?job_id=5)，点「已匹配」选首条商品，再点「新建型号」。可在[产品属性管理](http://127.0.0.1:8193/models)点「新增型号」试单栏。Ctrl+C 停止服务。可用 QA_PORT、QA_CHROME、QA_PLAYWRIGHT 调整端口、浏览器和模块路径。轨迹和临时库仅用于本地复核。

## 固定源码和关联回归

工作区同时有清洗任务规格必填规则的调整。关联回归 B6 的原始脚本会验证清洗任务缺产品类型时报错，只在旧规则下适用。复核历史回归时从本轮第一份快照运行。调宽用例 R6 检查未选品牌的拦截，适用两种规则。

```sh
export QA_OUTPUT_DIR="$PWD/outputs/create-model-resize-20261220/related-recheck-$(date +%Y%m%d-%H%M%S)"
(
  cd outputs/create-model-resize-20261220/source
  bash docs/model-brand-category-20261220/build.sh
  QA_PORT=8194 backend/.venv/bin/python docs/model-brand-category-20261220/browser.py
)
```

使用新目录固定当前集成版本并复跑本轮 R1–R7。这里的 esbuild 直接打包完整 main.tsx 和样式，使用项目依赖和生产模式。也可将打包命令替换为上面的 build.sh 执行类型检查和 Vite 生产构建。快照只收集本地复跑所需源码和手册，使用原项目依赖的软链接。check-existing.py 可在同一 QA_OUTPUT_DIR 下对仍存在的临时 SQLite 进行独立只读核对，不依赖下载文件。

```sh
export QA_OUTPUT_DIR="$PWD/outputs/create-model-resize-20261220/integration-recheck-$(date +%Y%m%d-%H%M%S)"
D=docs/create-model-resize-20261220
backend/.venv/bin/python "$D/snapshot.py"
(
  cd "$QA_OUTPUT_DIR/source"
  node frontend/scripts/sync-manual.mjs --check
  GOMAXPROCS=2 node "$D/build-isolated.cjs"
  QA_PORT=8196 backend/.venv/bin/python "$D/browser.py"
)
```

## 本次正式候选

本次在 0cecfdd 基础上仅添加新建型号调宽、手册、测试与发布复核材料。正式候选使用既有品牌筛选套件和本次调宽套件，两个服务各自新建临时数据库。项目使用 Node 20，运行时在根目录设置 QA_OUTPUT_DIR 为独立绝对路径，QA_NODE 为 Node 的完整路径。以下步骤用于本地复核。

```sh
D=docs/create-model-resize-20261220
B=docs/model-brand-category-20261220
mkdir -p "$QA_OUTPUT_DIR"
find frontend/src frontend/scripts -type f -print0 | xargs -0 shasum -a 256 > "$QA_OUTPUT_DIR/sources.sha256"
bash "$B/build.sh"
bash "$B/tests.sh" frontend
bash "$D/run-browser.sh"
bash "$D/run-browser.sh" related
backend/.venv/bin/python "$D/check-backend.py"
```

全量后端结果核对使用同级 review-sales-release-20261220 和 model-brand-category-release-20261220 目录中的真实报告及输入清单。check-backend.py 会比较后端 Git 差异、工作树文件、基准 XML、重跑标记和已生成的全量结果。完整报告生成后必须按项比较结果和失败消息。浏览器脚本的 related 入口仅延长等待和关闭轨迹内的连续视频截图，仍保存快照、独立截图及全部断言。

发布前 verify-release.py 核对源码、测试、浏览器、手册、SQL 和构建文件后打包。publish.py 仅用于已获授权的正式发布，核验远端主分支后由服务器拉取对应提交，在独占锁内验证父版本和运行镜像，只替换前端。对公网 HTTPS 登录页面和所有静态文件逐个比较哈希，检查新增交互、品牌筛选、销量汇总、手册文字和匿名访问限制。失败时自动尝试恢复先前镜像。手工回退需先在锁内核实现场仍为本版，再将 ltdata-frontend:before-model-resize-20261220 标记为 ltdata-frontend:latest，按 docker-compose.rds.yml 仅重建 frontend，核对 Nginx、资源和服务状态。不得覆盖更新版本或倒退 Git 历史。

本次用户明确允许在全部前端和隔离验收通过、后端输入一致且无新增失败或原因变化时，复用原后端全量报告。仅本次核对时可指定 QA_REUSE_UNCHANGED_BACKEND=1。核验脚本对照 bf8c118 的完整报告与 0cecfdd 的输入清单。现有部分重跑记录属于 0cecfdd，不能代替完整重跑。后续发布须依据当时的规范和授权重新判断。

[本次发布验收](发布验收.md) · [最终上线记录](../../outputs/create-model-resize-release-20261220/上线核验.md)
