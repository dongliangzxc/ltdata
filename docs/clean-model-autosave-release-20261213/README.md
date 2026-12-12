# 清洗补机型自动保存发布（2026-12-13）

基于正式08178a2，只发布商品复核下拉即时保存与移除确认完成按钮及对应手册。后端92个模块、API/worker容器、权限和数据库不更新。先独立发布候选全量/类型/构建及真实隔离验收，再本地提交推送、服务器拉取已提交代码构建并切换前端。deploy.sh带源文件、镜像及资源哈希检查；切换失败自动执行rollback.sh。

复跑本地业务验收见 ../clean-model-autosave-acceptance-20261212/README.md；原工作区验收结果与发布精确候选分开。production-browser.cjs正式验收只读，允许一次被浏览器拦截的自动保存请求作为客户端探针，所有业务写请求不出浏览器、不存正式token/trace/HAR；实际保存由隔离环境验证。实际下载手册与提交的生成文档逐字比较。

正式脚本用QA_RELEASE_DIR指定证据目录；生产状态采样脚本通过API容器stdin运行。所有准备工作、旧镜像、切换/正式浏览器/公网哈希及测试日志保存在outputs/clean-model-autosave-release-20261213。最终结论见 ../clean-model-autosave-release-20261213.md。

运行后端源码副本全量测试时，需在副本父目录保留本提交的sample_data和sql测试资源；本次初跑两项因缺少sql/init.sql失败，补齐同版本资源并重跑两项通过后合并比较，原始日志和重跑日志均保留。compare-pytest.py接受全量JUnit、旧基线JSON、输出路径及可选重跑JUnit。
