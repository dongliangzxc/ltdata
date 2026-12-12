# 检索处理后模块数字刷新验收

2026-12-12开始，2026-12-13完成收尾验收。仅本地修复和隔离测试，未提交、未部署。

- [测试用例与影响分析](测试用例.md)
- [验收结果](验收结果.md)
- [可复跑浏览器脚本](browser.cjs)
- [隔离数据库和真实应用启动器](server.py)
- [独立SQL核对](check-data.py)

从项目根目录执行完整页面验收（会构建当前前端、创建全新临时数据库和测试账号、运行Playwright及SQL检查、退出时停止服务）：

```sh
backend/.venv/bin/python docs/review-search-counts-acceptance-20261212/rerun.py
```

默认使用8096端口；端口被占用时用 `QA_PORT=18198` 指定其他空闲端口。测试站点只监听127.0.0.1，不接触正式库。`QA_OUTPUT_DIR` 可指定独立证据目录；`QA_NODE`、`QA_PLAYWRIGHT`、`QA_CHROME` 可替换本机运行时路径。默认不跳过构建；`QA_SKIP_BUILD=1` 仅供明确复用 `QA_DIST` 指向的已验证构建。

专项自动化：

```sh
node frontend/src/pages/Match/index.search-counts.test.cjs
cd backend
.venv/bin/python -m pytest tests/test_match_search_counts.py -q
```

完整前端回归、类型检查和构建，以及关联后端291个用例的执行范围、历史失败对比和最终页面证据，见验收结果。不要把浏览器脚本调试时的中间日志当作最终验收结果；最终整轮证据放在 `outputs/review-search-counts-20261212/run-verified/`。
