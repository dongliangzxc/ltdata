# 周度文件日期转元旦年周：发布流程

用户在知悉开发区全量存在既有失败且无新增后，于2026-12-15明确要求上线。以正式953c1c6建立独立工作树，保留全部已上线功能，仅加入已确认的周一至周日、含1月1日归新年W01及下游筛选/导出。遵循同名失败无新增、报错原因不变的对照口径，不声称全量全绿。

正式API99份模块只读提取，与Git基底逐份一致。候选只修改10个声明模块；worker以其自身93模块为基底，仅叠加data_period、clean_task_snapshot、schemas和exporter这4个公共周模块，避免把API其他已发布功能误灌入worker。其余模块完整哈希核对。

新增p93迁移接在正式p92之后，将raw_data、cleaned_data、clean_jobs、分析库published_items的week_of_month从SMALLINT扩为INT。保留原行、索引、默认值及月份/周期，不重写历史归属。元数据锁超时10秒，忙时中止。MySQL变更列类型需要COPY重建表，原始表约1280万行/9.2GiB（含索引），相关表写入期间可能等待；读取继续。部署前检查任务空闲及全局发布锁，迁移仅执行已提交Git版本；不将未上线p90分支接入正式迁移链。

完整基线/候选使用相同测试集与独立临时SQLite库；111项周度专项含400年、真实文件、清洗队列、迁移重入/回退保护。API/worker分别在独立MySQL8.0.36容器执行同一迁移、重复升级、安全降级、旧值/索引保留、真实队列清洗匹配发布与有年周阻止缩字段。前端全部、类型、构建及11项精确隔离浏览器通过后才准备提交包。

先本地测试、提交和推送，再由服务器获取Git提交构建。保留3个服务旧镜像；全局发布锁从预检到正式只读验收完成保持。验证当前Git/镜像/配置后，先执行p93，再切API、worker和前端。失败恢复本次拥有的旧镜像，数据库保持已扩容的INT，禁止自动缩字段。migration本身报错时保留原服务并记录可重入位置，不冒险混用未完成模式。

正式浏览器仅GET/HEAD，禁止业务POST/PUT/PATCH/DELETE，不上传正式测试数据/创建账号/规则/导出任务；临时JWT只在内存，不保存HAR、trace或凭据。用真实页面验证周次选择、有效/无效年周请求、月周及旧功能、权限、手册搜索/实际下载。成功上传、导出/清洗发布写入及状态流转在独立SQLite/MySQL证明。部署前后有限业务计数与采样不等于全库逐行比较。

证据目录：原工作区`outputs/jan1-week-release-20261215`。全量脚本`run-full-tests.py <backend> <junit.xml>`，按QA_TEST_SELECTION可选专项；对照`QA_RELEASE_DIR=... python compare-tests.py`。前端`QA_RELEASE_DIR=... node run-frontend.cjs`；隔离页面使用`QA_OUTPUT_DIR=.../isolated QA_PYTHON=<原backend/.venv/bin/python> python docs/jan1-week-acceptance-20261214/rerun.py`。MySQL复跑须使用隔离容器与jan1_qa_前缀的数据库；mysql-rehearsal.py强制127.0.0.1并拒绝其他库名。

原开发用例与证据见docs/jan1-week-acceptance-20261214。本文件提交时尚未上线，实际版本、结果、迁移时长和未覆盖项在发布记录中补录，以最终核验文件all_passed为true为准。

完整前后各2489项已执行；候选原始74失败/6错误中含1条过时严格XPASS，已移除并整文件复跑38通过/6预期失败，基线同文件1失败/37通过/6预期失败。合并后候选73失败/6错误均在基线同名同原因，无新增；原始全量及补充复跑分别保存。业务源码未因标记调整变化，完整回归不称全绿。
