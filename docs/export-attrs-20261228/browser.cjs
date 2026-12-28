const {chromium}=require(process.env.QA_PLAYWRIGHT||'/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=process.env.QA_SOURCE_ROOT||path.resolve(__dirname,'../..'),out=process.env.QA_OUTPUT_DIR||path.resolve(__dirname,'../../outputs/export-attrs-20261228/attrs');
const env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))),base=env.url,ids=env.ids;
assert.match(base, /^http:\/\/127\.0\.0\.1:\d+$/);
let browser,page
const contexts=[],report={checks:[],pageErrors:[],serverErrors:[]}
async function api(url,method='GET',body,p=page){
  return p.evaluate(async({url,method,body})=>{
    const r=await fetch(url,{
      method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},
      body:body?JSON.stringify(body):undefined
    })
    return {status:r.status,body:r.headers.get('content-type')?.includes('json')?await r.json():undefined}
  },{url,method,body})
}
async function login(username='audit_admin'){
  const c=await browser.newContext({viewport:{width:1700,height:1050},acceptDownloads:true})
  contexts.push({c,username})
  await c.tracing.start({screenshots:true,snapshots:true})
  const p=await c.newPage()
  p.setDefaultTimeout(60000)
  p.on('pageerror',e=>report.pageErrors.push(e.message))
  p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push(r.url())})
  await p.goto(base+'/login')
  await p.getByPlaceholder('用户名').fill(username)
  await p.getByPlaceholder('密码').fill('LocalAudit123!')
  await p.getByRole('button',{name:/登\s*录/}).click()
  await p.waitForURL(u=>u.pathname!='/login')
  return p
}
const save=()=>fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2))
async function check(name,fn){
  try{
    report.checks.push({name,status:'passed',evidence:await fn()})
    console.log('PASS',name)
  }catch(e){
    report.checks.push({name,status:'failed',error:e.stack})
    throw e
  }finally{save()}
}
const exportButton=(p=page)=>p.getByRole('button',{name:/导\s*出$/})
async function open(key,p=page){
  await Promise.all([
    p.waitForResponse(r=>r.url().includes('/'+ids.jobs[key]+'/summary')&&r.status()===200),
    p.goto(base+'/match?job_id='+ids.jobs[key])
  ])
  await p.getByText('清洗任务详情',{exact:true}).first().waitFor()
}
async function shot(name,p=page){
  await p.screenshot({path:path.join(out,name+'.png'),fullPage:true})
}
async function download(name,p=page){
  const [d]=await Promise.all([p.waitForEvent('download',{timeout:120000}),exportButton(p).click()])
  await d.saveAs(path.join(out,name+'.xlsx'))
}
(async()=>{browser=await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});page=await login();
const summary = async key => (await api('/api/match/'+ids.jobs[key]+'/summary')).body
const exportsFor = async key => (await api('/api/export/jobs?clean_job_id='+ids.jobs[key])).body.data
const submit = (key,p=page) => api('/api/export','POST',{clean_job_id:ids.jobs[key]},p)
let file
await check('月度任务仅剩待补属性，下载不改变队列和计数',async()=>{
  await open('attrs')
  await page.getByRole('tab',{name:/^待补属性/}).click()
  await page.getByText(/可导出本月数据/).waitFor()
  assert(await exportButton().isEnabled())
  const before=await summary('attrs')
  assert.equal(before.attrs_pending,1)
  assert.equal(before.confirmed,1)
  await shot('monthly')
  await download('monthly')
  const after=await summary('attrs')
  assert.deepEqual(after,before)
  file=(await exportsFor('attrs'))[0]
  assert.deepEqual(file.months,[202611])
  assert.equal(file.rows,1)
  assert.deepEqual(file.downloaders,['audit_admin'])
  return {after,rows:file.rows,months:file.months}
})
await check('同一月份筛选导出和匹配结果仍需清空待补',async()=>{
  const filtered=await api('/api/export','POST',{months:[202611],platforms:['jd'],category_code:'camera'})
  const reviewed=await api('/api/match/reviewed/export?clean_job_id='+ids.jobs.attrs+'&tab=confirmed')
  assert.equal(filtered.status,409)
  assert.equal(reviewed.status,409)
  return {filtered,reviewed}
})
await check('全部待补仍能导出，周度和混合待办仍拦截',async()=>{
  await open('model')
  await page.getByText(/可导出本月数据/).waitFor()
  await download('all-attrs')
  assert.equal((await exportsFor('model'))[0].rows,0)
  for(const key of ['url','pending']){
    await open(key)
    assert(await exportButton().isDisabled())
    assert.equal((await submit(key)).status,409)
    assert.equal((await exportsFor(key)).length,0)
    await shot(key+'-blocked')
  }
  return {allAttrs:await summary('model'),weekly:await summary('url'),mixed:await summary('pending')}
})
await check('下载、创建权限及导出历史',async()=>{
  const route='/api/export/download/'+file.token
  const limited=await login('audit_limited')
  await open('attrs',limited)
  await download('limited',limited)
  await limited.goto(base+'/export')
  const history=limited.locator('tr[data-row-key="'+file.id+'"]')
  const [d]=await Promise.all([limited.waitForEvent('download'),history.getByRole('button',{name:/下\s*载/}).click()])
  await d.saveAs(path.join(out,'history.xlsx'))
  await shot('history',limited)
  await limited.close()
  for(const user of ['audit_no_product','audit_no_category']){
    const p=await login(user)
    if(user==='audit_no_product'){
      await open('attrs',p)
      assert.equal(await exportButton(p).count(),0)
    }
    assert.equal((await submit('attrs',p)).status,403)
    assert.equal((await api(route,'GET',null,p)).status,403)
    await p.close()
  }
  assert.equal((await page.request.get(base+route)).status(),401)
  const names=(await exportsFor('attrs')).find(x=>x.id===file.id).downloaders
  assert.deepEqual(names,['audit_admin','audit_limited'])
  return {names,unauthorized:403,anonymous:401}
})
await check('发布不带出待补行',async()=>{
  const result=await api('/api/publish/run','POST',{clean_job_id:ids.jobs.attrs})
  assert.equal(result.status,200)
  assert.equal((await summary('attrs')).attrs_pending,1)
  return result.body
})
await check('手册搜索和下载', async()=>{
  await page.goto(base+'/manual')
  const query='仅剩待补属性时如何导出本月数据？'
  await page.getByRole('textbox',{name:'搜索使用手册'}).fill(query)
  await page.getByText(query,{exact:true}).waitFor()
  const [d]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()])
  await d.saveAs(path.join(out,'downloaded-manual.md'))
  await shot('manual')
  assert.equal(fs.readFileSync(path.join(out,'downloaded-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'))
  return {downloadExact:true}
})
await check('补完并确认后重新导出，历史快照保持原样',async()=>{
  await page.goto(base+'/match?job_id='+ids.jobs.attrs+'&view=models&model_status=attrs_pending')
  await page.getByRole('button',{name:'补型号属性',exact:true}).click()
  await page.locator('.ant-drawer .ant-form-item input').first().fill('8K')
  await page.getByRole('button',{name:'保存并确认本组'}).click()
  const [response]=await Promise.all([page.waitForResponse(r=>r.url().endsWith('/model-review/specs')&&r.request().method()==='PUT'),page.locator('.ant-modal-confirm:visible .ant-btn-primary').click()])
  assert.equal(response.status(),200)
  await open('attrs')
  const result=await summary('attrs')
  assert.equal(result.attrs_pending,0)
  assert.equal(result.confirmed,2)
  await download('resolved')
  await shot('resolved')
  const snapshot=await page.request.get(base+'/api/export/download/'+file.token,{headers:{Authorization:'Bearer '+await page.evaluate(()=>localStorage.getItem('token'))}})
  assert.equal(snapshot.status(),200)
  assert.deepEqual(await snapshot.body(),fs.readFileSync(path.join(out,'monthly.xlsx')))
  assert.deepEqual(report.pageErrors,[])
  assert.deepEqual(report.serverErrors,[])
  return result
})
})().catch(async e=>{
  report.failure=e.stack
  console.error(e)
  if(page){
    await shot('failure').catch(()=>{})
    fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText().catch(()=>''))
  }
  process.exitCode=1
}).finally(async()=>{
  save()
  for(const {c,username} of contexts){
    await c.tracing.stop({path:path.join(out,'trace-'+username+'.zip')})
    await c.close()
  }
  if(browser)await browser.close()
})
