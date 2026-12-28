# 复跑说明

在项目根目录运行。测试数据库、上传文件和导出路径均设在独立的临时目录。浏览器程序只使用回环地址和本地测试账号。运行前请确认 Python 虚拟环境、前端依赖和 Playwright 已安装，必要时用 QA_PLAYWRIGHT 和 QA_CHROME 指定路径。脚本不会连接正式数据库。

```bash
d="$PWD/outputs/attribute-check-20261228"
mkdir -p "$d/final"
node frontend/scripts/sync-manual.mjs --check
(cd frontend && npx tsc --noEmit && node node_modules/vite/bin/vite.js build --outDir "$d/dist")
QA_OUTPUT_DIR="$d/final" QA_NODE=node backend/.venv/bin/python docs/review-sales-20261220/run-tests.py --frontend
backend/.venv/bin/python docs/attribute-check-20261228/run-tests.py tests/ --disable-warnings --junitxml="$d/final/full.xml" > "$d/final/full.log" 2>&1
backend/.venv/bin/python docs/attribute-check-20261228/compare.py > "$d/final/compare.txt"
bash docs/attribute-check-20261228/related.sh
backend/.venv/bin/python docs/attribute-check-20261228/browser.py
```

在已有数据库使用本功能前，需要先按项目流程应用 Alembic 迁移 attribute_checks_20261228。迁移新增品类规则表、复核行任务属性及撤销快照列、跨月匹配索引。回退时删除这些新增数据，应事先备份。API 和清洗 worker 须使用一致版本。

需要手动检查时，可在完成前端构建后于项目根目录运行以下命令。打开终端显示的本机链接，用隔离测试账号 lock_admin 和密码 LocalAudit123! 登录，访问 /match?job_id=1。受限账号 lock_limited 仅有智能门锁工作台权限，lock_denied 无工作台权限，密码同上。按 Ctrl+C 结束。每次启动都新建数据库。

```bash
QA_DIST="$PWD/outputs/attribute-check-20261228/dist" QA_OUTPUT_DIR="$PWD/outputs/attribute-check-20261228/manual-preview" backend/.venv/bin/python docs/attribute-check-20261228/server.py
```
