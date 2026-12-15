const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_OUTPUT_DIR||path.join(root,'outputs/filtered-recovery-20261214'),env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))),base=env.url,ids=env.ids;
let browser,ctx,page;const report={checks:[],pageErrors:[],serverErrors:[]};
async function api(url,method='GET',body,p=page){return p.evaluate(async({url,method,body})=>{const r=await fetch(url,{method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});return{status:r.status,body:await r.json()};},{url,method,body})}
async function check(name,fn){if(process.env.QA_CASES&&!process.env.QA_CASES.split(',').some(x=>name.startsWith(x)))return;try{report.checks.push({name,status:'passed',evidence:await fn()});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.stack});throw e}finally{fs.writeFileSync(path.join(out,process.env.QA_REPORT||'browser-results.json'),JSON.stringify(report,null,2))}}
async function login(username='recovery_admin'){const c=await browser.newContext({viewport:{width:1800,height:1100},acceptDownloads:true});await c.tracing.start({screenshots:true,snapshots:true});const p=await c.newPage();p.setDefaultTimeout(20000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push(r.url())});await p.goto(base+'/login');await p.getByPlaceholder('用户名').fill(username);await p.getByPlaceholder('密码').fill('LocalAudit123!');await p.getByRole('button',{name:/登\s*录/}).click();await p.waitForURL(u=>u.pathname!='/login');return{c,p}}
async function shot(name,p=page){await p.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
const detail=(p=page)=>p.locator('.ant-card').filter({has:p.getByText('干扰项详情',{exact:true})}).last();
async function archive(i,p=page){await p.goto(base+'/match?job_id='+ids.main_job);await p.getByRole('tab',{name:/^干扰项过滤/}).click();await p.locator('.ant-list-item').first().waitFor();if(i!==undefined){await p.getByPlaceholder('搜索宝贝名称').fill(ids.filtered[i].title);await p.getByPlaceholder('搜索宝贝名称').press('Enter');await p.locator('.ant-list-item').filter({hasText:ids.filtered[i].title}).click();await detail(p).getByText(ids.filtered[i].title,{exact:true}).waitFor()}}
async function recover(i,p=page){await archive(i,p);await detail(p).getByRole('button',{name:'恢复/放行',exact:true}).click();const w=p.waitForResponse(r=>r.url().endsWith('/filtered-items/'+ids.filtered[i].id+'/recover')&&r.request().method()==='POST');await p.locator('.ant-popover:visible').getByRole('button',{name:'恢复/放行',exact:true}).click();assert.equal((await w).status(),200);await p.locator('.ant-list-item').filter({hasText:ids.filtered[i].title}).waitFor({state:'hidden'})}
const summary=()=>api('/api/match/'+ids.main_job+'/summary');
(async()=>{browser=await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});({c:ctx,p:page}=await login());
await check('R01 单条恢复取消/确认后立即回到已匹配队列及刷新计数',async()=>{
 await archive(0);const before=await summary();await shot('01-before-recovery');await detail().getByRole('button',{name:'恢复/放行',exact:true}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:/取\s*消/}).click();assert.equal((await api('/api/rules/filtered-items?clean_job_id='+ids.main_job+'&keyword=RESTORE-00')).body.total,1);
 await recover(0);const after=await summary();assert.equal(after.body.total,before.body.total+1);
 await page.getByRole('tab',{name:/^已匹配/}).click();await page.locator('.ant-list-item').filter({hasText:ids.filtered[0].title}).click();await page.getByText('当前型号',{exact:true}).waitFor();await shot('02-restored-matched');
 assert.equal((await api('/api/rules/filtered-items/'+ids.filtered[0].id+'/recover','POST')).status,404);return{cancelUnchanged:true,before:before.body,after:after.body,immediateVisible:true,duplicate:404};
});
await check('R02 未识别/零销量/空值商品恢复后可在真实复核队列找到',async()=>{
 for(const i of [1,2,3]){await recover(i);await page.getByRole('tab',{name:/^未识别品牌/}).click();await page.locator('.ant-list-item').filter({hasText:ids.filtered[i].title}).click();await page.getByText('详情处理',{exact:true}).waitFor();await shot('03-unknown-'+i)}return{rows:[1,2,3],queue:'未识别品牌'};
});
await check('R03 共享规则页批量恢复后回原任务、去重及空批量兼容',async()=>{
 await page.goto(base+'/rules?tab=filtered&job_id='+ids.main_job);await page.getByRole('tab',{name:'干扰项存档',exact:true}).click();const input=page.getByPlaceholder('搜索命中规则');await input.fill('RESTORE-05,RESTORE-06');await input.press('Enter');
 for(const i of [5,6])await page.locator('.ant-table-tbody tr').filter({hasText:ids.filtered[i].title}).getByRole('checkbox').check();
 const w=page.waitForResponse(r=>r.url().endsWith('/filtered-items/recover-batch')&&r.request().method()==='POST');await page.getByRole('button',{name:/批量恢复（2）/}).click();const r=await w;assert.deepEqual(await r.json(),{recovered:2});
 assert.deepEqual((await api('/api/rules/filtered-items/recover-batch','POST',{ids:[ids.filtered[5].id,ids.filtered[5].id,999999]})).body,{recovered:0});assert.deepEqual((await api('/api/rules/filtered-items/recover-batch','POST',{ids:[]})).body,{recovered:0});
 await page.goto(base+'/match?job_id='+ids.main_job);await page.getByRole('tab',{name:/^已匹配/}).click();for(const i of [5,6])await page.locator('.ant-list-item').filter({hasText:ids.filtered[i].title}).waitFor();await shot('04-batch-restored');return{batch:2,repeated:0,visible:true};
});
await check('R04 旧清洗记录缺失匹配时补齐且不重写已有人工数据',async()=>{
 await recover(4);await page.getByRole('tab',{name:/^已匹配/}).click();await page.locator('.ant-list-item').filter({hasText:ids.filtered[4].title}).waitFor();
 const manual=[];for(const x of ids.manual){const r=await api('/api/match/items/'+x.id+'/review-detail');assert.equal(r.body.match_status,x.status);manual.push({id:x.id,status:r.body.match_status})}
 const publish=await api('/api/publish/jobs?clean_job_id='+ids.main_job);assert.equal(publish.status,200);assert.equal((publish.body.data||publish.body.items||publish.body).length,0);await shot('05-gap-filled');return{manual,publish:publish.body};
});
await check('R05 真实恢复慢响应与跨任务隔离',async()=>{
 await archive();await page.locator('.ant-list-item').filter({hasText:ids.filtered[7].title}).click();let fetched,release;const f=new Promise(r=>fetched=r),gate=new Promise(r=>release=r);
 await page.route('**/filtered-items/'+ids.filtered[7].id+'/recover',async route=>{const response=await route.fetch();fetched();await gate;await route.fulfill({response})});
 await detail().getByRole('button',{name:'恢复/放行',exact:true}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:'恢复/放行',exact:true}).click();await f;
 const lateResponse=page.waitForResponse(r=>r.url().endsWith('/filtered-items/'+ids.filtered[7].id+'/recover'));setTimeout(()=>release(),3000);const control=page.locator('.ant-select').filter({hasText:/恢复验收-main/}).first();await control.locator('.ant-select-selector').click();await page.locator('.ant-select-dropdown:visible').getByText(/恢复验收-hidden/).click();await detail().getByText('PRIVATE-FILTER',{exact:true}).waitFor();
 release();await lateResponse;await detail().getByText('PRIVATE-FILTER',{exact:true}).waitFor();await page.unroute('**/filtered-items/'+ids.filtered[7].id+'/recover');await shot('06-late-cross-task');return{realPost:true,lateResponsePreservesTask:true};
});
await check('R06 忙碌/损坏记录失败不移除、匿名与权限边界',async()=>{
 assert.equal((await api('/api/rules/filtered-items/'+ids.busy_filtered+'/recover','POST')).status,409);assert.equal((await api('/api/rules/filtered-items/'+ids.broken_filtered+'/recover','POST')).status,404);assert.equal((await api('/api/rules/filtered-items/999999/recover','POST')).status,404);
 const {c,p}=await login('recovery_limited');try{
  assert.equal((await api('/api/rules/filtered-items/'+ids.hidden_filtered+'/recover','POST',undefined,p)).status,404);
  assert.deepEqual((await api('/api/rules/filtered-items/recover-batch','POST',{ids:[ids.filtered[8].id,ids.hidden_filtered]},p)).body,{recovered:1});
  assert.equal((await api('/api/rules/filtered-items?clean_job_id='+ids.hidden_job,'GET',undefined,p)).body.total,0);await p.goto(base+'/match?job_id='+ids.main_job);await p.getByRole('tab',{name:/^已匹配/}).click();await p.locator('.ant-list-item').filter({hasText:ids.filtered[8].title}).waitFor();await shot('07-limited',p);
 }finally{await c.tracing.stop({path:path.join(out,'trace-limited.zip')});await c.close()}
 const denied=await login('recovery_denied');try{for(const url of ['/api/rules/filtered-items/'+ids.filtered[9].id+'/recover','/api/rules/filtered-items/recover-batch'])assert.equal((await api(url,'POST',{ids:[ids.filtered[9].id]},denied.p)).status,403);await denied.p.goto(base+'/match?job_id='+ids.main_job);await denied.p.getByText('无权限访问',{exact:true}).waitFor();await shot('08-denied',denied.p)}finally{await denied.c.tracing.stop({path:path.join(out,'trace-denied.zip')});await denied.c.close()}
 assert.equal((await page.request.post(base+'/api/rules/filtered-items/'+ids.filtered[9].id+'/recover')).status(),401);return{busy:409,broken:404,hidden:404,module:403,anonymous:401};
});
await check('R07 旧版已恢复但缺失匹配记录通过检查并补齐修复',async()=>{
 const plan=await api('/api/clean/tasks/'+ids.main_job+'/completion');assert.equal(plan.status,200);assert.equal(plan.body.missing_results,1);assert.equal(plan.body.new_items,1);
 await page.goto(base+'/clean');const category=page.locator('.ant-select').filter({hasText:'全部品类'}).first();await category.locator('.ant-select-selector').click();await page.locator('.ant-select-dropdown:visible').getByText('摄像头',{exact:true}).click();const row=page.locator('.ant-table-tbody tr').filter({hasText:'恢复验收-main'});await row.getByRole('button',{name:'检查并补齐',exact:true}).click();await page.getByRole('dialog').getByText(/1 条缺少匹配结果/).waitFor();
 const w=page.waitForResponse(r=>r.url().endsWith('/tasks/'+ids.main_job+'/completion')&&r.request().method()==='POST');await page.getByRole('dialog').getByRole('button',{name:'补齐数据',exact:true}).click();assert.equal((await w).status(),200);
 await assertEventually(async()=>{const r=await api('/api/clean/tasks/'+ids.main_job+'/completion');return r.status===200&&r.body.missing_results===0});
 await page.goto(base+'/match?job_id='+ids.main_job);await page.getByRole('tab',{name:/^已匹配/}).click();await page.locator('.ant-list-item').filter({hasText:'RESTORE-legacy-recovered'}).waitFor();await shot('09-legacy-completed');return{missingBefore:1,missingAfter:0,newDispatchedAppended:1,realWorker:true};
});
await check('R08 恢复后不自动发布且未处理完仍禁止导出',async()=>{
 await page.goto(base+'/match?job_id='+ids.main_job);await page.getByRole('button',{name:/导\s*出/}).first().waitFor();assert.equal(await page.getByRole('button',{name:/导\s*出/}).first().isDisabled(),true);
 const blocked=await api('/api/export','POST',{clean_job_id:ids.main_job});assert.ok([400,409].includes(blocked.status),JSON.stringify(blocked));
 const pub=await api('/api/publish/jobs?clean_job_id='+ids.main_job);assert.equal((pub.body.data||pub.body.items||pub.body).length,0);await shot('10-export-and-publish');return{unfinishedExportBlocked:true,noAutomaticPublish:true};
});
await check('R09 关联已忽略恢复、已排除撤销仍可操作',async()=>{
 await page.goto(base+'/match?job_id='+ids.main_job);const card=()=>page.locator('.ant-card').filter({has:page.getByText('详情处理',{exact:true})}).last();
 await page.getByRole('tab',{name:/^已忽略/}).click();await page.locator('.ant-list-item').filter({hasText:ids.manual[1].title}).click();await card().getByRole('button',{name:/恢复处理$/}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:'恢复处理',exact:true}).click();await assertEventually(async()=>(await api('/api/match/items/'+ids.manual[1].id+'/review-detail')).body.match_status==='matched');
 await page.getByRole('tab',{name:/^已排除/}).click();await page.locator('.ant-list-item').filter({hasText:ids.manual[2].title}).click();await card().getByRole('button',{name:/撤销$/}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:/撤\s*销/}).click();await assertEventually(async()=>(await api('/api/match/items/'+ids.manual[2].id+'/review-detail')).body.match_status==='matched');
 await shot('11-related-restores');return{ignoredRestored:true,excludedReverted:true};
});
await check('R10 手册显示搜索与下载和生成源一致',async()=>{
 await page.goto(base+'/manual');await page.getByRole('textbox',{name:'搜索使用手册'}).fill('干扰项过滤：排序、销量与恢复');await page.getByText('干扰项过滤：排序、销量与恢复',{exact:true}).waitFor();await page.getByText(/确认后恢复到原清洗任务，并立即仅对该商品执行匹配/).waitFor();await shot('12-manual');
 const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()]);await download.saveAs(path.join(out,'downloaded-manual.md'));assert.equal(fs.readFileSync(path.join(out,'downloaded-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{sourceAndDownloadExact:true,pageErrors:0,server500:0};
});
await check('R11 恢复后手动发布和真实导出下载',async()=>{
 await page.goto(base+'/match?job_id='+ids.delivery_job);await page.getByRole('tab',{name:/^干扰项过滤/}).click();await detail().getByText('RESTORE-delivery',{exact:true}).waitFor();
 await detail().getByRole('button',{name:'恢复/放行',exact:true}).click();let w=page.waitForResponse(r=>r.url().endsWith('/filtered-items/'+ids.delivery_filtered+'/recover')&&r.request().method()==='POST');await page.locator('.ant-popover:visible').getByRole('button',{name:'恢复/放行',exact:true}).click();assert.equal((await w).status(),200);
 const pubBefore=await api('/api/publish/jobs?clean_job_id='+ids.delivery_job);assert.equal(pubBefore.body.data.length,0);
 w=page.waitForResponse(r=>r.url().endsWith('/api/publish/run')&&r.request().method()==='POST');await page.getByRole('button',{name:/发布到分析库/}).click();const pub=await w;const body=await pub.json();assert.equal(pub.status(),200);assert.equal(body.data.published_count,1);
 await page.getByRole('tab',{name:/^已匹配/}).click();await page.locator('.ant-list-item').filter({hasText:'RESTORE-delivery'}).waitFor();await shot('13-delivery-published');
 const [download]=await Promise.all([page.waitForEvent('download',{timeout:60000}),page.getByRole('button',{name:/导\s*出/}).first().click()]);await download.saveAs(path.join(out,'restored-delivery.xlsx'));await shot('14-delivery-exported');
 assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{publishOnlyAfterManualClick:true,publishedCount:1,actualDownload:download.suggestedFilename(),pageErrors:0,server500:0};
});
})().catch(async e=>{report.failure=e.stack;console.error(e);if(page){await shot('failure').catch(()=>{});fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText().catch(()=>''))}process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,process.env.QA_REPORT||'browser-results.json'),JSON.stringify(report,null,2));if(ctx)await ctx.tracing.stop({path:path.join(out,'trace-admin.zip')}).catch(()=>{});if(browser)await browser.close()});
async function assertEventually(fn){for(let i=0;i<50;i++){if(await fn())return;await new Promise(r=>setTimeout(r,200))}throw Error('condition not reached')}
