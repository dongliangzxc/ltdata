"""Verify the latest integrated source/evidence; no commit or deployment."""
import os,json,hashlib,subprocess,xml.etree.ElementTree as E
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);PRIMARY=Path(os.environ.get('QA_PRIMARY_WORKSPACE','/Users/linli04/Downloads/luotu'))
def read(name):return json.loads((OUT/name).read_text())
c=read('test-comparison.json');f=read('frontend/frontend-results.json');b=read('isolated-final/browser-results.json');s=read('isolated-final/data-verification.json');w=read('isolated-final/worker-results.json')
assert not c['introduced'] and not c['changed_reasons'] and c['candidate']['cases']-c['baseline']['cases']==23
assert len(f)>=87 and all(r['status']=='passed' for r in f)
assert len(b['checks'])==12 and all(r['status']=='passed' for r in b['checks']) and not b.get('failure') and not b['pageErrors'] and not b['serverErrors']
assert s['all_passed'] and len(s['checks'])==7
assert w['all_passed'] and w['real_worker_process'] and len(w['checks'])==9
assert (OUT/'isolated-final/downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
app={str(p.relative_to(ROOT/'backend')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT/'backend/app').rglob('*.py')};frozen={str(p.relative_to(OUT/'test-candidate/backend')):hashlib.sha256(p.read_bytes()).hexdigest() for p in (OUT/'test-candidate/backend/app').rglob('*.py')};assert app==frozen
files=['test_mapping_month_versions','test_mapping_previous_month','test_url_mapping_import_batches','test_url_mapping_enablement','test_batch_review_confirm','test_matcher_url_batches','test_url_mappings_api_permissions','test_model_db_importer']
cases=[r for r in E.parse(OUT/'candidate-full.xml').iter('testcase') if r.get('classname').split('.')[-1] in files];assert len(cases)==155 and all(r.find('failure') is None and r.find('error') is None for r in cases)
suite=E.Element('testsuite',{'tests':str(len(cases)),'failures':'0','errors':'0'});suite.extend(cases);E.ElementTree(suite).write(OUT/'special.xml',encoding='utf-8',xml_declaration=True)
base=subprocess.check_output(['git','rev-parse',(OUT/'base-revision.txt').read_text().strip()],cwd=ROOT,text=True).strip()
result={'feature_acceptance_passed':True,'production_deployed':False,'base_revision':base,'retained_upstream_features':['分发月度条数/销量及前3月对比','干扰项排序、销量及复核布局'],'backend_full':c['candidate'],'backend_baseline':c['baseline'],'new_cases_passed':23,'introduced_failures':[],'changed_failure_messages':{},'full_suite_all_green':False,'focused_cases_passed':155,'frontend_files_passed':len(f),'browser_groups_passed':12,'sql_verification_groups':7,'real_worker_cycles_passed':9,'manual_download_exact':True,'current_app_equals_full_test_snapshot':True,'app_module_count':len(app),'mysql_actual_migration_tested':False,'limits':['MySQL仅DDL及upsert离线验证，未实际迁移、锁竞争或验证生产API/worker镜像。','未做百万行压力、多用户并发写或正式业务写入。','旧单模块品类读取403与失败任务直接匹配409未纳入修复。','过去已被覆盖月份需重新导入。']}
(OUT/'acceptance-summary.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));(OUT/'candidate-app-manifest.json').write_text(json.dumps(app,indent=2))
record=f'''# 映射按月份保留与无月份兜底 · 2026-12-13

本地实现与隔离验收完成，**未上线、未提交、未推送**，未迁移或修改正式业务数据。开发与完整回归基底已更新到最新远端`{base}`，保留新合入的分发月度对比、干扰项排序/销量/布局及手册内容；不是以旧32cbb66覆盖其他发布。独立工作树：{ROOT}。

同一平台＋商品ID＋确认年月独立保存。先处理9月，再补6月，顺序不覆盖已有月份；同月重传只更新该月，人工启停也按版本保留。不同年份分开，无月份版本单独保存，另一月新建默认自动。导入、旧式型号库导入、单条/批量人工确认、任务恢复及复核详情均已调整。

默认按各条数据实际月份使用上一个自然月。无月份兜底采用向用户说明的逐链接建议：同平台和商品ID不存在上月版本时用无月份版；有上月版时不自动兜底，包括上月版被人工禁用。其他商品/平台不互相抑制。不自动用更早有月份版本补缺。人工启用仍优先；同时多个版本可用时优先上月、无月份、最新其他人工启用月份，每个URL只选一条。缺失业务月份不猜当前月。

手工编辑年月属于移动当前版本，目标月已存在则409并保留双方；保留两个年月应新增或导入。p92以生成年月键替换旧唯一约束，空月份也不能重复，原数据和人工状态保留；同链接已有多个版本时拒绝降级，避免删历史。**过去已被覆盖的月份无法自动恢复，需要重新导入源文件。**

## 最终集成验证

| 检查 | 实际结果 |
|---|---|
| 完整后端 | 基底{c['baseline']['cases']}项，候选{c['candidate']['cases']}项；新增23项通过，{c['candidate']['passed_including_xpass']}通过（含意外通过）、{c['candidate']['failures']}既有失败、{c['candidate']['errors']}既有错误、{c['candidate']['skipped_including_xfail']}跳过（含预期失败）。失败名称与消息逐项同基底、新增失败0，不是全绿。[对比]({OUT}/test-comparison.json) |
| 本次及关联专项 | 从最新完整候选结果提取的155项全部通过，含版本、导入、批量/单条确认、缓存/批次、权限、型号库及迁移保护。[JUnit]({OUT}/special.xml) |
| 前端/类型/构建 | {len(f)}个测试文件通过，类型检查和当前生产构建通过。[逐文件]({OUT}/frontend/frontend-results.json)、[构建与浏览器日志]({OUT}/browser-final.log) |
| 真实浏览器 | 最新集成代码12组通过：原月/周/混合月任务、跨页启停、权限、创建编辑、同月/跨月导入、9月→6月→9月、兜底/禁用/人工/恢复/删除、混合月一键确认、手册真实下载及1024布局。异常/500为0。[逐项]({OUT}/isolated-final/browser-results.json)、[轨迹]({OUT}/isolated-final/trace.zip) |
| 独立SQL | 页面操作后以及真实worker操作后，均核对7组：各月份实际保存型号/人工状态、任务结果和仅删除临时记录。[核对]({OUT}/isolated-final/data-verification.json) |
| 独立worker | 同一个实际worker常驻进程执行9轮：9月→6月→9月，外部会话增删上月版本及切换人工/自动；缓存开启仍即时生效。[结果]({OUT}/isolated-final/worker-results.json)、[日志]({OUT}/isolated-final/worker.log) |
| 手册 | 共享源、生成文档同步，当前构建搜索和下载通过；下载与生成Markdown逐字节相同。标题为“优先使用上一个月链接，无月份按需兜底”。[实际下载]({OUT}/isolated-final/downloaded-manual.md) |
| 迁移 | SQLite真实p91→p92、旧行保留、多月后拒绝降级、清理仅测试新增版后隔离降级/重升；MySQL DDL、生成列唯一键/顺序及upsert离线验证。未做真实MySQL迁移。 |
| 源码 | 当前{len(app)}个Python模块逐项与完整候选快照哈希一致。[指纹]({OUT}/candidate-app-manifest.json) |

先在32cbb66完成一轮验收，随后发现其他远端发布，合入最新e2476ec后完整复验；早期证据保留在上级目录，最终以本integrated-e2476ec为准。第一次扩展批量样例误将候选评分填为0.9，接口使用整数90，曾产生测试接口500；已修正fixture并完整复跑，未修改业务评分规则，最初失败日志保留在上级isolated。

## 未覆盖与环境差异

测试全部使用独立SQLite、临时目录及账号，密码PBKDF2，关闭LLM/翻译/统计预热；页面阶段真实后台匹配线程、额外独立真实worker，无模拟业务接口。本机无MySQL/Docker，**未执行实际MySQL迁移、MySQL锁竞争、正式镜像演练、百万行压力、多用户并发写或正式业务写入**。不能把SQLite结果等同这些场景通过，上线前仍需独立MySQL和实际API/worker镜像演练；不可直接复用只迁移p91的旧发布脚本。

本次新增关联检查覆盖完整现有后端（含新分发及干扰项用例）和全部前端测试；新分发/干扰项完整页面验收证据由各自已有验收记录提供，本次未重跑其所有页面写入流程，不表述为所有关联功能全绿。单模块品类读取403、失败任务直接匹配409未纳入修复，浏览器实际检查权限边界并使用允许的重新处理入口。

[用例与影响范围]({ROOT}/docs/mapping-month-versions-acceptance-20261213/用例与影响范围.md)、[复跑入口]({ROOT}/docs/mapping-month-versions-acceptance-20261213/README.md)、[摘要]({OUT}/acceptance-summary.json)。
'''
for p in [ROOT/'docs/mapping-month-versions-acceptance-20261213/验收结果.md',ROOT/'docs/mapping-month-versions-acceptance-20261213.md',PRIMARY/'docs/mapping-month-versions-acceptance-20261213.md']:p.write_text(record)
for root in [ROOT,PRIMARY]:
 p=root/'问题记录.md';lines=p.read_text().splitlines();active=False
 for i,line in enumerate(lines):
  if line=='## 映射按月份保留与无月份兜底（2026-12-13）':active=True
  elif line.startswith('## '):active=False
  if active and line.startswith('| 5 |'):
   lines[i]=f'| 5 | 实现、手册及上线状态？ | 已合入最新远端{base[:7]}，保留分发月度对比和干扰项优化；155专项、{len(f)}前端文件、12组浏览器、7组SQL、实际worker9轮通过。完整{c["candidate"]["cases"]}项相同{c["candidate"]["failures"]}失败/{c["candidate"]["errors"]}错误、新增0。手册本地源/生成/下载一致，未上线、未提交推送、未正式迁移；MySQL实际演练未覆盖。见docs/mapping-month-versions-acceptance-20261213.md。 | ✅ 本地实现与集成验收完成，未上线 |'
 p.write_text('\n'.join(lines)+'\n')
print(json.dumps(result,ensure_ascii=False,indent=2))
