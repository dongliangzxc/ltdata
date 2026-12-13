本次用例、依赖分析及复跑说明见[用例与影响范围](./用例与影响范围.md)，实际结果见[验收结果](./验收结果.md)。

默认运行：

```sh
python3 docs/recent-model-acceptance-20261212/rerun.py
```

脚本依次进行前端类型检查、隔离构建、一次性数据库和账号初始化、真实Playwright/API及独立SQL核对，并停止测试服务。环境差异、截图、轨迹、下载样本及逐项结果保存在 `outputs/recent-model-20261212/`，不访问正式数据。
