# 清洗任务产品系列筛选与属性布局验收

入口：清洗任务详情 → 商品复核。新增按当前关联型号的产品系列检索；移除属性卡中的品类字段要求定义区，保留当前型号属性、自动补充属性和现有业务按钮。切到不支持系列的干扰项过滤时，清空关键词并回退商品名称。

可复跑入口：

```sh
backend/.venv/bin/python docs/clean-series-filter-acceptance-20261210/rerun.py
cd backend && .venv/bin/python -m pytest tests/test_match_series_filter.py -q
```

`rerun.py` 会检查8081/8082端口空闲、构建当前前端及修改前快照、启动两个隔离服务、运行Playwright和独立SQL核对，并关闭服务。需要保留本次本地 `outputs/clean-series-filter-20261210/before/` 快照（包含本轮开始前已有的未提交修改，不能用HEAD替代）；Node可通过QA_NODE指定。浏览器使用本机Chrome与现有Playwright。真实后端接口、全新SQLite主库/分析库、临时文件目录及测试账号；无正式库写入，不模拟业务接口。

[用例与影响范围](用例与影响范围.md) / [验收结果](验收结果.md)。输出、截图、下载样本、轨迹及逐项JSON位于 `outputs/clean-series-filter-20261210/`。已于2026-12-10上线，正式部署范围和验证见[发布记录](../clean-series-filter-release-20261210.md)。
