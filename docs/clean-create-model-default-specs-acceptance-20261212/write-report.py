"""Write the delivery report strictly from saved final evidence."""
import json,os
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-create-model-default-specs-20261212'))
br=json.loads((OUT/'browser-results.json').read_text());data=json.loads((OUT/'data-verification.json').read_text());reg=json.loads((OUT/'final-regression-review.json').read_text());final=json.loads((OUT/'final-backend-result.json').read_text());reg['candidate']=final;schema=json.loads((OUT/'schema-scope.json').read_text())
assert all(c['status']=='passed' for c in br['checks']) and data['status']=='passed' and reg['sameFailures'] and not final['newFailuresComparedToBaseline'] and set(final['changedTestedDependenciesAfterSnapshot']) <= {'app/models/schemas.py'} and not schema['changedAffectedClasses']
rows='\n'.join('| '+c['name']+' | 通过 | '+json.dumps(c['evidence'],ensure_ascii=False).replace('|','\\|')+' |' for c in br['checks'])
failures='\n'.join('- `'+name+'`' for name in reg['candidate']['failures'])
text=f'''# 清洗任务新建型号默认补属性：验收结果（2026-12-12～13）

## 交付结论

已本地实现：清洗商品复核、批量选用及型号分组共用的新建型号弹窗，默认选中按钮「补型号并补属性」，直接显示必填/选填属性；主动点击「只补型号」才隐藏属性、使用「仅保存型号」。切回补属性需重新填写，取消或创建后重开恢复默认。保存中禁止切换方式。产品属性管理继续要求品类必填属性，不出现延后选项。没有改后端接口、权限或数据模型。

本次没有上线，没有写正式平台，没有创建Git提交。现有工作区包含其他功能改动，本次保留这些改动。浏览器仅对临时样本操作，不能把本报告表述为整个系统或所有关联链路已全部通过。

## 执行结果

| 检查 | 实际结果 |
|---|---|
| 需求回归可检出旧代码 | 对Git中修改前组件执行新增测试，明确检出默认false，应为true；baseline-unit.log |
| 前端全部测试 | {reg['frontend']['files']}个测试文件，失败{len(reg['frontend']['failed'])} |
| TypeScript/前端构建 | 通过；typecheck.log、build.log、build-final.log |
| Playwright真实页面/API | {len(br['checks'])}组通过；JS异常{len(br['pageErrors'])}，API 500错误{len(br['serverErrors'])} |
| SQL与数据隔离 | 四个新型号、四条新属性；仅指定两条耳机商品变更，其他商品型号及状态、字段定义不变，原始数据与任务条数不变；data-verification.json |
| 手册站内/搜索/下载/生成 | 通过；下载manual.md与docs/使用手册.md逐字节一致；默认方式、显式延后、重开默认及错误处理文案已同步 |
| 后端关联11文件 | {reg['candidate']['passed']}通过，{len(reg['candidate']['failures'])}失败；第一轮候选与校正隔离夹具后的基线失败集合相同；最终快照相对基线无新增失败 |
| 全项目后端 | 未执行；运行实际依赖的11个文件，无Git提交 |

后端失败未修复、未掩盖，不能称后端全绿。主要涉及已有测试鉴权夹具缺失、品牌/品类规范化期望、任务搜索品类权限断言、旧Match DummyQuery/SQL结构等。全部失败节点如下，具体断言见backend-final.log和XML：

{failures}

扩展基线首轮少复制alembic/sql辅助文件，三个品牌静态迁移测试出现FileNotFoundError；补齐原文件后这三项单独重跑全部通过，保留原始失败记录与backend-baseline-fixture-recheck.log/xml，不将夹具错误算作业务基线失败。final-regression-review.json同时记录原始与校正结果。并行工作期间公共后端和其他测试也发生改动，已列入concurrentChanges；因此额外固定最新app源码、所选测试及conftest快照，重跑相同11文件；结果见final-backend-result.json和backend-final.log/xml，除schemas.py外最终受测依赖哈希一致。schemas.py后续仅货币输出DTO CurrencyAmountsOut发生并行变化，另做AST比较，20个相关型号/属性/匹配/账号数据类一致（schema-scope.json）；该货币DTO改动的业务语义不在本次回归保证内。没有覆盖或撤销其他工作。

## 浏览器逐项结果

全部前置条件、操作和预期见[完整测试用例](测试用例.md)。

| 用例 | 状态 | 实际证据 |
|---|---|---|
{rows}

## 环境、证据与复跑

当前前端构建到本次独立dist；手册因其他任务新增汇率章节刷新构建后，复用原临时数据库续跑14–17，保留1–13的通过证据和原始轨迹。，真实FastAPI接口、全新临时SQLite主库/分析库、上传和导出目录、管理员/受限/无菜单权限临时账号；PBKDF2测试哈希，关闭后台清洗、LLM、翻译和统计预热，XR图为隔离SVG。正式环境为MySQL，未在正式环境写入验证。测试结束服务自动停止。

证据目录：[outputs/clean-create-model-default-specs-20261212](../../outputs/clean-create-model-default-specs-20261212/)。包含逐项JSON、数据库前后快照、SQL核对、后端基线/候选日志及XML、源文件哈希、前端测试日志、下载手册、截图和各账号Playwright轨迹。关键界面：[默认补属性](../../outputs/clean-create-model-default-specs-20261212/10-default-specs.png)、[主动只补型号](../../outputs/clean-create-model-default-specs-20261212/12-model-only.png)、[XR预览和1024布局](../../outputs/clean-create-model-default-specs-20261212/17-xr-default-1024.png)、[手册](../../outputs/clean-create-model-default-specs-20261212/14-manual.png)。

早期执行发现验收脚本未等待确认响应、共享frontend/dist被其他构建替换，以及高负载下服务启动超时；已分别修正响应等待、改为独立构建目录及延长就绪等待，再执行当前真实流程。另外已修正Ant Design按钮式单选控件的验收点击方式（点击可见按钮文字而非隐藏input）。保留attempt1/attempt2/attempt3/attempt4/attempt5结果供追溯，不把它们作为最终通过证据。构建使用本机可加载Rollup原生扩展的Node20路径；无需改项目依赖。

复跑命令见[README](README.md)。`regression.py`默认复制完整静态辅助文件；`rerun.py`默认重新类型检查和构建，不需要复用既有环境。`QA_USE_EXISTING_BUILD=1`仅用于构建已完成后的启动重试，不是默认验收方式。

## 未覆盖和不适用

本次不改版本冲突、属性编辑、导出核对批次、发布及映射逻辑，未重新端到端操作导出核对→补属性→发布全链路；有关共享状态由既有前后端测试回归。型号失效弹窗与批量共用创建路径，覆盖静态调用及前端用例，未单独构造浏览器失效型号写入。新建品牌子弹窗未改，跑加载/搜索及品牌后端回归，未新增品牌浏览器写入。并发创建压力、创建途中切任务/关闭和保存中修改其他字段未单独端到端测试；过时元数据、类别切换及校验过时、重复409和跨任务数据不变已覆盖。未运行正式MySQL或正式页面写入，手册仅本地同步，尚未上线。
'''
(CODE/'验收结果.md').write_text(text)
print('Wrote',CODE/'验收结果.md')
