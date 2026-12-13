const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_OUTPUT_DIR||path.join(root,'outputs/mapping-month-versions-20261213');
const env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))),base=env.url;
let browser,context,page;const report={checks:[],pageErrors:[],serverErrors:[]};
async function check(name,fn){if(process.env.QA_ONLY&&!name.startsWith(process.env.QA_ONLY))return;try{const data=await fn();report.checks.push({name,status:'passed',data});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.stack});throw e}finally{fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2))}}
async function api(url,method='GET',body,p=page){return p.evaluate(async({url,method,body})=>{const r=await fetch(url,{method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});return{status:r.status,body:await r.json()};},{url,method,body})}
async function login(name='audit_admin'){const c=await browser.newContext({viewport:{width:1600,height:1050},acceptDownloads:true}),p=await c.newPage();p.setDefaultTimeout(30000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push({url:r.url(),status:r.status()})});await p.goto(base+'/url-mappings');await p.getByPlaceholder('用户名').fill(name);await p.getByPlaceholder('密码').fill('LocalAudit123!');await p.getByRole('button',{name:/登\s*录/}).click();await p.waitForURL(u=>u.pathname!='/login');await p.goto(base+'/url-mappings');await p.waitForLoadState('networkidle');return{c,p}}
async function selectCategory(label='耳机',p=page){await p.locator('.ant-select').filter({hasText:'品类筛选'}).locator('input').click();await p.locator('.ant-select-dropdown:visible').getByText(label,{exact:true}).click();await p.waitForLoadState('networkidle')}
async function month(value){const input=page.getByRole('textbox',{name:'处理月份'});await input.fill(value);await input.press('Enter');await page.getByText(`处理 ${value} 数据时`,{exact:false}).waitFor();await page.waitForLoadState('networkidle')}
async function list(m=202611,params=''){const r=await api(`/api/url-mappings?category_code=headphone&processing_month=${m}&page_size=200${params}`);assert.equal(r.status,200);return r.body.items}
async function selectFormMonth(dialog,label){const input=dialog.getByLabel('映射确认月份',{exact:true});await input.press('ArrowDown');const listId=await input.getAttribute('aria-controls');const option=page.locator('.ant-select-dropdown').filter({has:page.locator(`[id="${listId}"]`)}).locator('.ant-select-item-option-active');for(let i=0;i<12;i++){if((await option.textContent())?.trim()===label){await input.press('Enter');return}await input.press('ArrowDown')}throw Error('Month option not found '+label)}
async function selectOnly(ids){await page.getByRole('checkbox',{name:'全选筛选结果',exact:false}).uncheck();for(const id of ids)await page.locator(`tr[data-row-key="${id}"] input[type=checkbox]`).check()}
async function rerun(job){
 await page.goto(base+'/match?job_id='+job);await page.getByRole('button',{name:'应用规则并重新处理当前任务',exact:true}).click();
 const dialog=page.getByRole('dialog').filter({hasText:'应用规则并重新处理当前任务？'});
 const [response]=await Promise.all([page.waitForResponse(r=>r.url().includes(`/api/clean/tasks/${job}/rerun-with-current-rules`)&&r.request().method()==='POST'),dialog.getByRole('button',{name:/确\s*定|OK/}).click()]);
 assert.equal(response.status(),200,JSON.stringify(await response.json()));await page.getByText(/重新处理完成/).waitFor();await page.waitForLoadState('networkidle');
 const started=await api('/api/match/run','POST',{clean_job_id:job});assert.equal(started.status,200,JSON.stringify(started));let done=false;
 for(let i=0;i<100;i++){const r=await api('/api/match/progress/'+job);if(r.body.status==='done'){done=true;break}if(r.body.status==='error')throw Error(JSON.stringify(r));await page.waitForTimeout(150)}assert(done,'real background matching must complete');
 await page.reload();await page.waitForLoadState('networkidle');const r=await api(`/api/match/${job}/summary`);assert.equal(r.status,200);return r.body;
}

(async()=>{
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});({c:context,p:page}=await login());await context.tracing.start({screenshots:true,snapshots:true});
 await check('B01 先选品类、查看11月默认仅10月启用及状态筛选',async()=>{
   await page.getByText('请先选择品类，再查看映射数据',{exact:false}).first().waitFor();await selectCategory();await month('2026-11');const items=await list();assert.equal(items.length,29);assert.equal(items.filter(x=>x.is_enabled).length,26);assert(items.filter(x=>x.is_enabled).every(x=>x.data_month===10||x.item_id==='11005'));assert.equal(items.find(x=>x.item_id==='11005').is_enabled,true);
   await page.locator('.ant-select').filter({hasText:'启用状态'}).locator('input').click();await page.locator('.ant-select-dropdown:visible').getByText('已启用',{exact:true}).click();await page.waitForLoadState('networkidle');assert.match(await page.locator('body').innerText(),/26/);await page.screenshot({path:path.join(out,'01-november-auto.png'),fullPage:true});return{enabled:26,total:29};
 });
 await check('B02 清除状态筛选、跨页全选排除后禁用及恢复自动',async()=>{
   // Clearing status via the selector's clear icon returns all 29 rows.
   const status=page.locator('.ant-select').filter({hasText:'已启用'}).first();await status.hover();await status.locator('.ant-select-clear').click();await page.waitForLoadState('networkidle');
   const items=await list(),excluded=items.find(x=>x.item_id==='12023');await page.locator(`tr[data-row-key="${excluded.id}"] input[type=checkbox]`).uncheck();await page.getByRole('button',{name:'禁用已选记录',exact:true}).click();await page.getByText(/已禁用 28 条映射/).waitFor();assert.deepEqual((await list()).filter(x=>x.is_enabled).map(x=>x.id),[excluded.id]);
   await page.getByRole('checkbox',{name:'全选筛选结果',exact:false}).check();await page.getByRole('button').filter({hasText:'恢复自动'}).click();await page.getByText(/已恢复自动 28 条映射/).waitFor();assert.equal((await list()).filter(x=>x.is_enabled).length,26);await page.screenshot({path:path.join(out,'02-cross-page-restore.png'),fullPage:true});return{selected:28,excluded:1,pages:2};
 });
 await check('B03 人工启用9月、跨月保持、恢复自动及跨年',async()=>{
   // Use search so the September row is reachable on the first page.
   await page.getByPlaceholder('搜索 item_id / 型号 / 品牌').fill('11001');await page.getByPlaceholder('搜索 item_id / 型号 / 品牌').press('Enter');await page.waitForLoadState('networkidle');await page.getByRole('button',{name:'启用已选记录',exact:true}).click();await page.getByText(/已启用 1 条映射/).waitFor();assert.equal((await list()).find(x=>x.item_id==='11001').enablement_auto,false);
   await month('2026-12');assert.equal((await list(202612)).filter(x=>x.is_enabled).length,3);await page.getByRole('checkbox',{name:'全选筛选结果',exact:false}).check();await page.getByRole('button').filter({hasText:'恢复自动'}).click();await page.getByText(/已恢复自动 1 条映射/).waitFor();assert.deepEqual((await list(202612)).filter(x=>x.is_enabled).map(x=>x.item_id).sort(),['11003','11005']);
   await month('2027-01');assert.deepEqual((await list(202701)).filter(x=>x.is_enabled).map(x=>x.item_id).sort(),['11004','11005']);await page.screenshot({path:path.join(out,'03-cross-year.png'),fullPage:true});return{manualPersists:true,january:'2026-12'};
 });
 await check('B04 历史11月、12月、多月和周度任务真实页面重新匹配',async()=>{
   const summaries={};for(const [name,id] of Object.entries(env.jobs)){summaries[name]=await rerun(id);await page.screenshot({path:path.join(out,`04-match-${name}.png`),fullPage:true})}
   // Exact per-row status is verified against the isolated DB after the browser run.
   return summaries;
 });
 await check('B05 权限及非法月份、计数冲突不写入',async()=>{
   const {c,p}=await login('audit_operator');await selectCategory('耳机',p);assert.equal((await api('/api/url-mappings/bulk-status','POST',{category_code:'camera',is_enabled:null},p)).status,403);assert.equal((await api('/api/url-mappings/category-count?category_code=camera', 'GET',undefined,p)).status,403);assert.equal((await api('/api/url-mappings/bulk-delete','POST',{category_code:'camera',expected_count:1},p)).status,403);await c.close();
   const workbench=await login('audit_workbench_only');assert.equal((await api('/api/categories','GET',undefined,workbench.p)).status,403);await workbench.c.close();
   const denied=await login('audit_denied');assert.equal((await api('/api/url-mappings/bulk-status','POST',{category_code:'headphone',is_enabled:true},denied.p)).status,403);await denied.c.close();
   assert.equal((await page.request.get(base+'/api/url-mappings')).status(),401);
   const before=await list();assert.equal((await api('/api/url-mappings/bulk-status','POST',{category_code:'headphone',processing_month:202613,is_enabled:true})).status,422);assert.equal((await api('/api/url-mappings/bulk-status','POST',{category_code:'headphone',expected_count:900,is_enabled:true})).status,409);assert.deepEqual(await list(),before);return{category:403,module:403,anonymous:401,invalid:422,conflict:409};
 });
 await check('B06 真实新增和编辑月份、默认自动及重复异常',async()=>{
   await page.goto(base+'/url-mappings');await selectCategory();await page.getByRole('button',{name:/新\s*增/}).click();const d=page.getByRole('dialog');await d.getByLabel('平台',{exact:true}).click();await page.locator('.ant-select-dropdown:visible').getByText('京东 (JD)',{exact:true}).click();
   await d.getByLabel('item_id',{exact:true}).fill('19001');await d.getByLabel('型号',{exact:true}).click();await page.locator('.ant-select-dropdown:visible').getByText(/AUDIT-X9000/).click();
   await d.getByLabel('映射确认年份',{exact:true}).fill('2026');await selectFormMonth(d,'10 月');await d.getByRole('button',{name:/确\s*定|OK/}).click();await page.getByText('已新增',{exact:true}).waitFor();const created=(await list()).find(x=>x.item_id==='19001');assert(created&&created.enablement_auto&&created.is_enabled);
   await page.locator(`tr[data-row-key="${created.id}"]`).getByRole('button',{name:/编\s*辑/}).click();await selectFormMonth(d,'11 月');await d.getByRole('button',{name:/确\s*定|OK/}).click();await page.getByText('已更新',{exact:true}).waitFor();assert.equal((await list()).find(x=>x.id===created.id).is_enabled,false);assert.equal((await list(202612)).find(x=>x.id===created.id).is_enabled,true);await page.screenshot({path:path.join(out,'05-create-edit.png'),fullPage:true});
   // API supplement verifies uniqueness without creating a second record.
   assert.equal((await api('/api/url-mappings','POST',{platform:'jd',item_id:'19001',model_id:created.model_id,data_year:2026,data_month:11})).status,409);return{id:created.id,auto:true,duplicate:409};
 });
 await check('B08 真实页面映射导入、重复导入保留人工设置',async()=>{
   const file=path.join(out,'mapping-import.csv');fs.writeFileSync(file,'platform,item_url,brand_code,model_code\njd,https://item.jd.com/19002.html,AUDIT,AUDIT-X9000\n');
   async function importFile(value){await page.getByRole('button',{name:/导入 Excel/}).click();const d=page.getByRole('dialog').filter({hasText:'批量导入'});await d.locator('.ant-select-selector').first().click();await page.locator('.ant-select-dropdown:visible').getByText('耳机 (headphone)',{exact:true}).click();const input=d.getByPlaceholder('请选择这份映射资料对应的月份');await input.fill(value);await input.press('Enter');await d.locator('input[type=file]').setInputFiles(file);await d.getByRole('button',{name:'确认入库',exact:true}).click();await d.getByRole('button',{name:/完\s*成/}).waitFor();await page.screenshot({path:path.join(out,'06-import-'+value+'.png'),fullPage:true});await d.getByRole('button',{name:/完\s*成/}).click();await page.waitForLoadState('networkidle')}
   await page.goto(base+'/url-mappings');await selectCategory();await importFile('2026-10');let row=(await list()).find(x=>x.item_id==='19002');assert(row.enablement_auto&&row.is_enabled);
   assert.equal((await api('/api/url-mappings/bulk-status','POST',{category_code:'headphone',include_ids:[row.id],is_enabled:true})).status,200);await importFile('2026-09');const versions=(await list(202612)).filter(x=>x.item_id==='19002');assert.equal(versions.length,2);row=versions.find(x=>x.data_month===10);assert.equal(row.enablement_auto,false);assert.equal(row.is_enabled,true);assert.equal(versions.find(x=>x.data_month===9).enablement_auto,true);await importFile('2026-10');assert.equal((await list()).filter(x=>x.item_id==='19002').length,2);return{firstAuto:true,sameMonthManualPreserved:true,distinctMonths:[9,10]};
 });
 await check('B09 按处理月状态预览、取消及实际删除临时映射',async()=>{
   await page.goto(base+'/url-mappings');await selectCategory();await month('2026-11');await page.getByPlaceholder('搜索 item_id / 型号 / 品牌').fill('19001');await page.getByPlaceholder('搜索 item_id / 型号 / 品牌').press('Enter');await page.waitForLoadState('networkidle');
   await page.locator('.ant-select').filter({hasText:'启用状态'}).locator('input').click();await page.locator('.ant-select-dropdown:visible').getByText('已禁用',{exact:true}).click();await page.waitForLoadState('networkidle');
   await page.getByRole('button',{name:/删除已选记录/}).click();let d=page.getByRole('dialog').filter({hasText:'批量删除已选映射'});await d.getByText(/共 1 条/).waitFor();assert.match(await d.innerText(),/处理月份[\s\S]*2026-11/);await page.screenshot({path:path.join(out,'09-delete-preview.png'),fullPage:true});await d.getByRole('button',{name:/取\s*消/}).click();assert((await list()).some(x=>x.item_id==='19001'));
   await page.getByRole('button',{name:/删除已选记录/}).click();d=page.getByRole('dialog').filter({hasText:'批量删除已选映射'});await d.getByText(/共 1 条/).waitFor();await d.getByRole('button',{name:'确认删除',exact:true}).click();await page.getByText('已删除 1 条映射',{exact:true}).waitFor();assert(!(await list()).some(x=>x.item_id==='19001'));assert((await list()).some(x=>x.item_id==='19002'));return{preview:1,cancelWrites:0,deleted:1,importedLinkRetained:true};
 });

 await check('B10 同一链接按月导入，先9月再6月再9月真实任务处理',async()=>{
   await page.goto(base+'/url-mappings');await selectCategory();
   async function uploadVersion(value,code){
     const file=path.join(out,'monthly-'+value+'.csv');fs.writeFileSync(file,'platform,item_url,brand_code,model_code\njd,https://item.jd.com/19500.html,AUDIT,'+code+'\n');
     await page.getByRole('button',{name:/导入 Excel/}).click();const d=page.getByRole('dialog').filter({hasText:'批量导入'});
     await d.locator('.ant-select-selector').first().click();await page.locator('.ant-select-dropdown:visible').getByText('耳机 (headphone)',{exact:true}).click();const input=d.getByPlaceholder('请选择这份映射资料对应的月份');await input.fill(value);await input.press('Enter');await d.locator('input[type=file]').setInputFiles(file);await d.getByRole('button',{name:'确认入库',exact:true}).click();await d.getByRole('button',{name:/完\s*成/}).waitFor();await d.getByRole('button',{name:/完\s*成/}).click();await page.waitForLoadState('networkidle');
   }
   await uploadVersion('2026-08','AUDIT-AUG9000');await uploadVersion('2026-05','AUDIT-MAY9000');await uploadVersion('2026-08','AUDIT-AUG9000');
   const versions=(await list()).filter(x=>x.item_id==='19500');assert.equal(versions.length,2);assert.equal(versions.find(x=>x.data_month===8).model_id,env.version_models.august);assert.equal(versions.find(x=>x.data_month===5).model_id,env.version_models.may);
   const summaries=[];for(const name of ['september','june','september']){const summary=await rerun(env.version_jobs[name]);assert.equal(summary.url_matched,1);summaries.push({name,summary});await page.screenshot({path:path.join(out,'10-monthly-'+name+'.png'),fullPage:true})}
   return{periods:[202608,202605],summaries};
 });
 await check('B11 无月份逐链接兜底，上月禁用不绕过，人工启用和恢复自动',async()=>{
   const create=async(year,month,model)=>{const r=await api('/api/url-mappings','POST',{platform:'jd',item_id:'19510',item_url:'https://item.jd.com/19510.html',model_id:model,category_code:'headphone',data_year:year,data_month:month});assert.equal(r.status,200);return r.body};
   const undated=await create(null,null,env.version_models.may);assert.equal((await list()).find(x=>x.id===undated.id).is_enabled,true);assert.equal((await rerun(env.version_jobs.fallback)).url_matched,1);
   const october=await create(2026,10,env.version_models.august);assert.equal((await list()).find(x=>x.id===undated.id).is_enabled,false);assert.equal((await rerun(env.version_jobs.fallback)).url_matched,1);
   async function mappingPage(){await page.goto(base+'/url-mappings');await selectCategory();await month('2026-11');const input=page.getByPlaceholder('搜索 item_id / 型号 / 品牌');await input.fill('19510');await input.press('Enter');await page.waitForLoadState('networkidle')}
   await mappingPage();await selectOnly([october.id]);await page.getByRole('button',{name:'禁用已选记录',exact:true}).click();await page.getByText(/已禁用 1 条映射/).waitFor();let versions=(await list()).filter(x=>x.item_id==='19510');assert(versions.every(x=>!x.is_enabled));assert.equal((await rerun(env.version_jobs.fallback)).pending,1);
   await mappingPage();await selectOnly([undated.id]);await page.getByRole('button',{name:'启用已选记录',exact:true}).click();await page.getByText(/已启用 1 条映射/).waitFor();assert.equal((await rerun(env.version_jobs.fallback)).url_matched,1);
   await mappingPage();await selectOnly([undated.id]);await page.getByRole('button').filter({hasText:'恢复自动'}).click();await page.getByText(/已恢复自动 1 条映射/).waitFor();assert.equal((await list()).find(x=>x.id===undated.id).is_enabled,false);assert.equal((await rerun(env.version_jobs.fallback)).pending,1);
   assert.equal((await api('/api/url-mappings/'+october.id,'DELETE')).status,200);assert.equal((await list()).find(x=>x.id===undated.id).is_enabled,true);assert.equal((await rerun(env.version_jobs.fallback)).url_matched,1);await mappingPage();await page.screenshot({path:path.join(out,'11-undated-fallback.png'),fullPage:true});return{sameLinkFallback:true,disabledNotBypassed:true,manualEnable:true,restoreAuto:true,deletePreviousRestoresFallback:true};
 });

 await check('B12 混合月份商品在真实页面一键确认，分月写入并保留原禁用',async()=>{
   await page.goto(base+'/match?job_id='+env.batch_job);await page.getByText('任务复核工作台',{exact:true}).waitFor();await page.getByRole('tab',{name:/^待确认/}).click();await page.getByText('批量核对月度商品',{exact:true}).first().waitFor();await page.getByRole('button',{name:'勾选当前页',exact:true}).click();await page.getByRole('button',{name:/一键确认/}).click();
   const d=page.getByRole('dialog').filter({hasText:'将确认 2 条到所选型号'});const search=d.getByRole('combobox');await search.fill('CAMERA-BATCH9000');await page.locator('.ant-select-dropdown:visible').getByText(/CAMERA-BATCH9000/).click();
   const[response]=await Promise.all([page.waitForResponse(r=>r.url().includes('/batch-confirm')&&r.request().method()==='POST'),d.getByRole('button',{name:'确认并更新映射',exact:true}).click()]);assert.equal(response.status(),200);const result=await response.json();assert.equal(result.success,2);assert.equal(result.failed,0);
   const versions=await api('/api/url-mappings?category_code=camera&keyword=19520&processing_month=202610');assert.equal(versions.status,200);assert.equal(versions.body.items.length,2);assert(versions.body.items.every(x=>x.model_id===env.batch_model));assert.equal(versions.body.items.find(x=>x.data_month===9).enablement_auto,false);assert.equal(versions.body.items.find(x=>x.data_month===6).enablement_auto,true);await page.screenshot({path:path.join(out,'12-batch-month-confirm.png'),fullPage:true});return{success:2,periods:[202609,202606],manualDisablePreserved:true};
 });
 await check('B07 手册搜索显示及下载逐字一致、1024宽度',async()=>{
   await page.goto(base+'/manual');await page.getByRole('textbox',{name:'搜索使用手册'}).fill('上一个月');await page.getByText('优先使用上一个月链接，无月份按需兜底',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'07-manual.png'),fullPage:true});const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()]);await download.saveAs(path.join(out,'downloaded-manual.md'));assert.equal(fs.readFileSync(path.join(out,'downloaded-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));
   await page.setViewportSize({width:1024,height:900});await page.goto(base+'/url-mappings');await selectCategory();await month('2026-11');await page.getByRole('button').filter({hasText:'恢复自动'}).waitFor();await page.screenshot({path:path.join(out,'08-mapping-1024.png'),fullPage:true});assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{manualExact:true,pageErrors:0,serverErrors:0};
 });
})().catch(async e=>{report.failure=e.stack;console.error(e);if(page){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText().catch(()=>''))}process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2));if(context)await context.tracing.stop({path:path.join(out,'trace.zip')}).catch(()=>{});if(browser)await browser.close()});
