const { chromium } = require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict'), {execFileSync} = require('node:child_process')
const root=path.resolve(__dirname,'../..'), out=process.env.QA_OUTPUT_DIR||path.join(root,'outputs/dispatch-export-permissions-20261210')
const env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))), base=env.url, ids=env.ids
const report={checks:[],pageErrors:[],serverErrors:[]}; let browser, admin, reader, denied, exported
async function login(name) {
  const ctx=await browser.newContext({viewport:{width:1700,height:1050},acceptDownloads:true})
  await ctx.tracing.start({screenshots:true,snapshots:true})
  const p=await ctx.newPage(); p.setDefaultTimeout(12000)
  p.on('pageerror',e=>report.pageErrors.push(e.message))
  p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push([r.status(),r.url()])})
  await p.goto(base+'/login'); await p.getByPlaceholder('用户名').fill(name); await p.getByPlaceholder('密码').fill('LocalAudit123!')
  await p.getByRole('button',{name:/登\s*录/}).click(); await p.waitForURL(u=>u.pathname!='/login')
  return {ctx,p}
}
async function api(p,url,method='GET',body) {
  return p.evaluate(async({url,method,body})=>{const r=await fetch(url,{method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)}); const text=await r.text();let data;try{data=JSON.parse(text)}catch{data={bytes:text.length}}return{status:r.status,data}}, {url,method,body})
}
async function check(name,fn){try{const evidence=await fn();report.checks.push({name,status:'passed',evidence});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.stack});throw e}finally{fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2))}}
async function shot(p,name){await p.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
const panel=p=>p.getByRole('tabpanel').filter({visible:true})
async function select(p,control,text){await control.locator('.ant-select-selector').click();await p.locator('.ant-select-dropdown:visible').getByText(text,{exact:true}).click()}
async function editGrant(codes) {
  const p=admin.p;await p.goto(base+'/users');await p.getByRole('row').filter({has:p.getByText('grant_reader',{exact:true})}).getByRole('button',{name:/编辑/}).click()
  const modal=p.getByRole('dialog'); const field=modal.locator('.ant-form-item').filter({hasText:'分发结果下载品类'})
  if(codes.length) await select(p,field.locator('.ant-select'),codes[0]); else await field.locator('.ant-select-selection-item-remove').click()
  await shot(p,codes.length?'02a-grant-editor':'06a-revoke-editor')
  const response=p.waitForResponse(r=>r.url().endsWith('/api/users/'+ids.grant_reader)&&r.request().method()==='PATCH')
  await modal.getByRole('button',{name:/保\s*存/}).click();assert.equal((await response).status(),200);await modal.waitFor({state:'hidden'})
}
async function openExport(p){await p.goto(base+'/dispatch');await p.getByRole('tab',{name:'分发结果下载',exact:true}).click()}
async function createExport(p,weekly=false) {
  const active=p.locator('.ant-tabs-tabpane-active')
  if(weekly) await select(p,active.locator('.ant-select').first(),'周度')
  // Select platform alone, exercising implicit multi-category scope.
  const platform=active.locator('.ant-select').filter({hasText:'选择平台'});await select(p,platform,'京东')
  const response=p.waitForResponse(r=>r.url().endsWith('/api/dispatch/export')&&r.request().method()==='POST')
  await active.getByRole('button',{name:'创建导出任务'}).click();const r=await response;assert.equal(r.status(),202)
  const jid=(await r.json()).job_id
  let job;for(let n=0;n<80;n++){job=(await api(p,'/api/dispatch/export/jobs/'+jid)).data;if(job.status==='done'||job.status==='error')break;await new Promise(resolve=>setTimeout(resolve,100))}
  assert.equal(job.status,'done',JSON.stringify(job));await active.getByRole('button',{name:'刷新列表',exact:true}).click()
  const row=active.locator('tr[data-row-key="'+jid+'"]')
  await row.getByRole('button',{name:/下载$/}).waitFor()
  const [download]=await Promise.all([p.waitForEvent('download'),row.getByRole('button',{name:/下载$/}).click()])
  const saved=path.join(out,weekly?'weekly.xlsx':'monthly.xlsx');await download.saveAs(saved)
  const values=JSON.parse(execFileSync(path.join(root,'backend/.venv/bin/python'),['-c','import openpyxl,json,sys; w=openpyxl.load_workbook(sys.argv[1]); print(json.dumps([str(v) for s in w for r in s.values for v in r],ensure_ascii=False))',saved],{encoding:'utf8'}))
  assert(values.includes('授权验收-'+(weekly?'week':'month')+'-headphone'));assert(!values.some(v=>v.includes('speaker')))
  return{jid,job,file:saved,rowsContainOnlyHeadphone:true}
}
(async()=>{
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
 admin=await login('grant_admin')
 assert.match(base,/^http:\/\/127\.0\.0\.1:/)
 assert.equal((await api(admin.p,'/api/users/'+ids.grant_reader,'PATCH',{dispatch_export_categories:[]})).status,200)
 for(const job of (await api(admin.p,'/api/dispatch/export/jobs')).data.items)if(![ids.mixed,ids.legacy].includes(job.job_id))assert.equal((await api(admin.p,'/api/dispatch/export/jobs/'+job.job_id,'DELETE')).status,200)
 reader=await login('grant_reader');denied=await login('grant_denied')
 await check('B01 默认拒绝及原分发Tab关联回归',async()=>{
   const p=reader.p;await p.goto(base+'/dispatch');await p.getByRole('tab',{name:'分发管理',exact:true}).waitFor()
   assert.equal(await p.getByRole('tab',{name:'分发结果下载',exact:true}).count(),0)
   for(const tab of ['批量补分发','分发规则','规则命中核对']){await p.getByRole('tab',{name:tab,exact:true}).click();await p.locator('.ant-tabs-tabpane-active').waitFor()}
   for(const url of ['/api/dispatch/rules','/api/dispatch/batches','/api/dispatch/rule-coverage?months=202612'])assert.equal((await api(p,url)).status,200)
   assert.equal((await api(p,'/api/dispatch/export/jobs')).status,403)
   assert.equal((await api(p,'/api/users')).status,403)
   await shot(p,'01-default-deny');return{downloadTabHidden:true,otherTabs:4,managementAPIs:200,userManagement:403}
 })
 await check('B02 管理员逐人授权并回显',async()=>{
   await editGrant(['耳机']);let u=(await api(admin.p,'/api/users?keyword=grant_reader')).data.data[0]
   assert.deepEqual(u.dispatch_export_categories,['headphone']);await shot(admin.p,'02-user-grant')
   await reader.p.reload();await openExport(reader.p)
   const category=reader.p.locator('.ant-tabs-tabpane-active .ant-select').filter({hasText:'选择品类'})
   await category.locator('.ant-select-selector').click();const drop=reader.p.locator('.ant-select-dropdown:visible');await drop.getByText('耳机',{exact:true}).waitFor();assert.equal(await drop.getByText('耳机',{exact:true}).count(),1);assert.equal(await drop.getByText('音箱',{exact:true}).count(),0);await reader.p.keyboard.press('Escape')
   await shot(reader.p,'03-restricted-export');return{savedGrant:u.dispatch_export_categories,options:['耳机']}
 })
 await check('B03 正常月度创建、进度、实际下载与下载记录',async()=>{
   exported=await createExport(reader.p);const list=(await api(reader.p,'/api/dispatch/export/jobs')).data
   assert.equal(list.total,1);assert.equal((await api(reader.p,'/api/dispatch/export/jobs/'+ids.mixed)).status,403)
   assert.equal((await api(reader.p,'/api/dispatch/export/jobs/'+ids.legacy)).status,403)
   await shot(reader.p,'04-monthly-download');return exported
 })
 await check('B04 越权、匿名、共享表替代下载入口与状态不变',async()=>{
   const p=reader.p, before=(await api(admin.p,'/api/dispatch/export/jobs/'+exported.jid)).data
   assert.equal((await api(p,'/api/dispatch/export','POST',{category_code:'speaker'})).status,403)
   assert.equal((await api(p,'/api/dispatch/export','POST',{category_code:'headphone',month:202613})).status,400)
   assert.equal((await api(p,'/api/dispatch/export','POST',{category_code:'headphone',month:202001})).status,400)
   assert.equal((await api(p,'/api/dispatch/export/download/qa-mixed')).status,403)
   assert.equal((await api(p,'/api/dispatch/export/jobs/'+ids.mixed,'DELETE')).status,403)
   for(const prefix of ['workbench','analytics'])assert.equal((await p.request.get(base+'/api/'+prefix+'/download/'+exported.job.download_url.split('/').pop())).status(),404)
   assert.equal((await api(p,'/api/workbench/export/jobs/'+exported.jid)).status,404)
   assert.equal((await p.request.get(base+exported.job.download_url)).status(),401)
   assert.equal((await api(denied.p,exported.job.download_url)).status,403)
   const blank=await api(p,'/api/dispatch/export','POST',{category_code:'   ',platform:' jd ',month:202612});assert.equal(blank.status,202)
   let blankJob;for(let i=0;i<80;i++){blankJob=(await api(p,'/api/dispatch/export/jobs/'+blank.data.job_id)).data;if(['done','error'].includes(blankJob.status))break;await new Promise(r=>setTimeout(r,100))}
   assert.equal(blankJob.status,'done');const blankFile=await p.request.get(base+blankJob.download_url,{headers:{Authorization:'Bearer '+await p.evaluate(()=>localStorage.getItem('token'))}});assert.equal(blankFile.status(),200)
   const blankPath=path.join(out,'whitespace.xlsx');fs.writeFileSync(blankPath,await blankFile.body())
   const values=JSON.parse(execFileSync(path.join(root,'backend/.venv/bin/python'),['-c','import openpyxl,json,sys;w=openpyxl.load_workbook(sys.argv[1]);print(json.dumps([str(v) for s in w for r in s.values for v in r]))',blankPath],{encoding:'utf8'}));assert(values.includes('授权验收-month-headphone'));assert(!values.some(v=>v.includes('speaker')))
   assert.equal((await api(p,'/api/dispatch/export/jobs/'+blank.data.job_id,'DELETE')).status,200)
   const after=(await api(admin.p,'/api/dispatch/export/jobs/'+exported.jid)).data;assert.deepEqual(after.downloaders,before.downloaders)
   return{unauthorized:403,anonymous:401,alternativeRoutes:404,downloadersUnchanged:true,whitespaceScopePreserved:true}
 })
 await check('B05 周度下载与原历史批次导出关联回归',async()=>{
   await openExport(reader.p);const weekly=await createExport(reader.p,true)
   assert.equal((await api(reader.p,'/api/dispatch/batches/'+ids.batch_month+'/export?category_code=speaker')).status,403)
   const response=await reader.p.request.get(base+'/api/dispatch/batches/'+ids.batch_month+'/export?category_code=headphone',{headers:{Authorization:'Bearer '+await reader.p.evaluate(()=>localStorage.getItem('token'))}})
   assert.equal(response.status(),200);fs.writeFileSync(path.join(out,'batch.xlsx'),await response.body())
   await shot(reader.p,'05-weekly-download');return weekly
 })
 await check('B06 撤权即时失效、文件保留、刷新隐藏及恢复授权',async()=>{
   await editGrant([])
   assert.equal((await api(reader.p,exported.job.download_url)).status,403)
   assert.equal((await api(reader.p,'/api/dispatch/export/jobs/'+exported.jid,'DELETE')).status,403)
   assert.equal((await api(admin.p,exported.job.download_url)).status,200)
   await reader.p.reload();assert.equal(await reader.p.getByRole('tab',{name:'分发结果下载',exact:true}).count(),0);await shot(reader.p,'06-revoked')
   await editGrant(['耳机']);await reader.p.reload();await openExport(reader.p)
   assert.equal((await api(reader.p,'/api/dispatch/export/jobs/'+exported.jid)).status,200)
   const row=reader.p.locator('.ant-tabs-tabpane-active tr[data-row-key="'+exported.jid+'"]')
   await row.getByRole('button',{name:/删除$/}).click();const response=reader.p.waitForResponse(r=>r.url().endsWith('/api/dispatch/export/jobs/'+exported.jid)&&r.request().method()==='DELETE')
   await reader.p.locator('.ant-popover:visible').getByRole('button',{name:/确\s*定|删\s*除|确\s*认/}).click();assert.equal((await response).status(),200)
   assert.equal((await api(admin.p,'/api/dispatch/export/jobs/'+exported.jid)).status,404)
   return{revocationImmediate:true,adminFileStillAvailable:true,restore:true,deleted:200}
 })
 await check('B07 管理员全品类、目录限制和其他下载入口兼容',async()=>{
   await openExport(admin.p);assert.equal((await api(admin.p,'/api/dispatch/export/jobs/'+ids.legacy)).status,200)
   const u=await login('grant_no_directory');try{assert.equal((await api(u.p,'/api/dispatch/export/jobs')).status,403)}finally{await u.ctx.close()}
   for(const prefix of ['workbench','analytics'])assert.equal((await admin.p.request.get(base+'/api/'+prefix+'/download/qa-'+prefix)).status(),200)
   assert.equal((await admin.p.request.get(base+'/api/upload/download-jobs/'+ids.upload_download+'/download?token=qa-original')).status(),200)
   assert.equal((await admin.p.request.post(base+'/api/auth/login',{data:{username:'grant_disabled',password:'LocalAudit123!'}})).status(),401)
   await shot(admin.p,'07-admin');return{adminAll:true,directoryDenied:403,nativeDownloads:3,disabledLogin:401}
 })
 await check('B08 手册站内搜索、显示与实际下载一致',async()=>{
   const p=admin.p;await p.goto(base+'/manual');await p.getByRole('textbox',{name:'搜索使用手册'}).fill('分发结果下载品类')
   await p.getByText('按人员授权分发结果下载品类',{exact:true}).first().waitFor();await shot(p,'08-manual')
   const [d]=await Promise.all([p.waitForEvent('download'),p.getByRole('button',{name:/下载完整手册/}).click()]);const f=path.join(out,'downloaded-manual.md');await d.saveAs(f)
   assert.equal(fs.readFileSync(f,'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[])
   return{downloadMatchesSource:true,pageErrors:0,serverErrors:0}
 })
})().catch(async e=>{report.failure=e.stack;console.error(e);if(reader){await shot(reader.p,'failure').catch(()=>{});fs.writeFileSync(path.join(out,'failure-body.txt'),await reader.p.locator('body').innerText().catch(()=>''))}process.exitCode=1}).finally(async()=>{
 fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2))
 for(const [name,session] of [['admin',admin],['reader',reader],['denied',denied]])if(session){await session.ctx.tracing.stop({path:path.join(out,name+'-trace.zip')}).catch(()=>{});await session.ctx.close()}
 if(browser)await browser.close()
})
