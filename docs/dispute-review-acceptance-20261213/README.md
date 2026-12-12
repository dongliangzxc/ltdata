# 清洗任务争议复核验收

功能入口：清洗任务详情 → 商品复核 → 详情顶部「暂存争议」。保留已保存型号，填写原因转入「争议复核」，核实后继续选型或撤销。

- [完整用例和依赖范围](测试用例.md)
- [验收结果](验收结果.md)
- 业务源码：`frontend/src/pages/Match/index.tsx`、`backend/app/api/match_api.py`
- 新增后端：`backend/tests/test_dispute_review.py`
- 新增前端：`frontend/src/pages/Match/index.dispute.test.cjs`、`frontend/src/pages/Manual/index.dispute.test.cjs`
- 手册共享源：`frontend/src/pages/Manual/content.json`；生成版：`docs/使用手册.md`；站内真实下载逐字校验。

从项目根目录复跑完整浏览器验收：

```sh
backend/.venv/bin/python docs/dispute-review-acceptance-20261213/rerun.py
```

每次创建独立临时数据库和文件目录，用当前源码构建UI，启动真实API，先复跑原有补型号/候选/批量/新建/权限/发布导出，再执行争议流转及SQL、Excel核对。默认端口8094；占用时通过 `QA_PORT` 指定空闲端口。`QA_OUTPUT_DIR` 指定独立输出目录。`QA_NODE`、`QA_PLAYWRIGHT`、`QA_CHROME` 可替换本机对应路径。`QA_REUSE_BUILD=1` 只用于明确已完成构建的情况；可用 `QA_DIST` 指向该构建目录。

`regression-browser.cjs` 复用2026-12-12补型号验收，并对齐当前工作区已存在的「处理完成继续下一条」行为：清空草稿前先在同一页重新选回目标条目，避免把另一条的空下拉当作清空失败。`browser.cjs` 的忽略、排除、恢复与带加载图标的提交按钮按可访问名称后缀定位，兼容Ant Design图标名称和中文空格。

新增测试：

```sh
backend/.venv/bin/python -m pytest backend/tests/test_dispute_review.py -q
node frontend/src/pages/Match/index.dispute.test.cjs
node frontend/src/pages/Manual/index.dispute.test.cjs
```

`compare-baseline.py` 在临时副本中只移除本次后端争议原因校验，复跑关联失败项，不修改业务工作区。全部执行日志、截图、轨迹、真实下载和SQL快照保存在 `outputs/dispute-review-20261213/`。

未部署，未写正式业务数据；隔离SQLite与正式MySQL差异和全量回归未通过项在验收结果中单列。
