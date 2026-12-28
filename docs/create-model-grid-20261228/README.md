# 新建型号品类属性自动分列

[影响分析与测试用例](测试用例.md) · [执行记录](验收结果.md)

在仓库根目录执行。需要项目后端虚拟环境、前端依赖、Playwright 和 Chrome。默认使用本机 Codex 运行时的 Playwright 及系统 Chrome，可设置 QA_PLAYWRIGHT 和 QA_CHROME。若工作区有并行任务，可先固定一份源码，保证构建、手册、数据库服务使用同一版本。每次用新目录，避免混用证据。

```sh
export QA_OUTPUT_DIR="$PWD/outputs/create-model-grid-20261228/recheck-$(date +%Y%m%d-%H%M%S)"
export QA_PORT=8298
D=docs/create-model-grid-20261228
B=docs/model-brand-category-20261220
bash "$B/build.sh"
bash "$B/tests.sh" frontend
backend/.venv/bin/python "$D/browser.py"
for suite in create-model-resize-20261220 clean-brand-only-20261220; do
  dest="$QA_OUTPUT_DIR/$suite"
  mkdir -p "$dest"
  ln -s "$QA_OUTPUT_DIR/dist" "$dest/dist"
  QA_PORT=$((QA_PORT + 1))
  QA_OUTPUT_DIR="$dest" backend/.venv/bin/python "docs/$suite/browser.py"
done
bash "$B/tests.sh" backend
```

后端专项存在失败时返回非零。需要比对相同版本的改前基线时，将原始 baseline.xml 复制至新目录后执行 `backend/.venv/bin/python "$B/compare.py"`。脚本比较每个用例的状态，错误原因另查日志。

## 本地入口

完成构建后执行 `backend/.venv/bin/python "$D/browser.py" --preview`，在[隔离任务](http://127.0.0.1:8298/match?job_id=5)用 [audit_admin 临时账号](../create-model-layout-acceptance-20261214/server.py)登录，点「待确认」第一条商品，打开「新建型号」。拖动左右边缘或中间分割线。也可在[产品属性管理](http://127.0.0.1:8298/models)新增型号，选择 Many fields 试填。用 Ctrl+C 停止服务。

环境使用临时 SQLite 主库与分析库、独立文件目录和 PBKDF2 测试账号，关闭后台清洗、统计预热、翻译与外部模型。图片使用本地测试图。仅关联脚本的字段加载失败用例中断一次请求。轨迹包含临时登录信息，仅供本地复核。
