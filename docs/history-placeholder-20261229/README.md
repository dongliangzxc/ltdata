# 海外历史库导入与清洗品牌参考

[用例与影响](测试用例.md) · [验收结果](验收结果.md)

在项目根目录使用本机 Node、项目 Python 虚拟环境、Chrome 和 Playwright。复跑用新输出目录，原证据与基线保留。支持 QA_PORT、QA_CHROME、QA_PLAYWRIGHT。脚本不连接正式数据库。

```sh
D=docs/history-placeholder-20261229
export QA_OUTPUT_DIR="$PWD/outputs/history-placeholder-20261229/retest-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$QA_OUTPUT_DIR"
backend/.venv/bin/python "$D/reproduce.py" > "$QA_OUTPUT_DIR/reproduce-after.json"
bash docs/model-brand-category-20261220/build.sh
bash docs/model-brand-category-20261220/tests.sh frontend
backend/.venv/bin/python "$D/browser.py"
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$QA_OUTPUT_DIR/green.xml" tests/test_{historical_import,historical_matcher,review_fields,mapping_previous_month,matcher,match_transfer}.py > "$QA_OUTPUT_DIR/green.log" 2>&1
bash "$D/tests.sh" after
backend/.venv/bin/python docs/overseas-fuzzy-acceptance-20261213/run-tests.py backend "$QA_OUTPUT_DIR/full.xml" > "$QA_OUTPUT_DIR/full.log" 2>&1
cp outputs/history-placeholder-20261229/{baseline,full-before}.xml "$QA_OUTPUT_DIR/"
backend/.venv/bin/python "$D/compare.py"
```

关联与全量回归如有失败会非零退出，继续执行后续比对。改动前的 baseline.xml、reproduce-before.json 分别来自原工作区的 tests.sh baseline 和 reproduce.py --before。全量基线由 baseline.py 在临时副本中使用已保存的改前三份后端源码，还原原测试集合后运行。不要用当前源码替换改前证据。

手工入口在构建并生成合成表后运行 `backend/.venv/bin/python "$D/browser.py" --preview`，进入 [本地历史库](http://127.0.0.1:8279/historical)，账号见 server.py。上传输出目录中的空净.xlsx，核对后合并上传空净补录.xlsx 与空净附表.xlsx。在[测试任务](http://127.0.0.1:8279/match?job_id=1)应用规则并重新处理，检查[只清洗品牌](http://127.0.0.1:8279/brand-clean?clean_job_id=1)。Ctrl+C 停止。仅使用临时账号和合成商品，轨迹包含临时测试会话，限本地验收。
