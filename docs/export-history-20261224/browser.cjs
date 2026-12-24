const {chromium} = require(process.env.QA_PLAYWRIGHT || '/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const out = process.env.QA_OUTPUT_DIR
const {url, ids} = JSON.parse(fs.readFileSync(path.join(out,'environment.json')))
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
const checks = [], errors = [], sessions = []
let browser, admin, monthly, limited
const save = () => fs.writeFileSync(path.join(out,'results.json'),JSON.stringify({checks, errors},null,2))
async function test(name, fn) {
  try {
    checks.push({name, result:'pass', evidence:await fn()})
    console.log('PASS', name)
  } catch(e) {
    checks.push({name, result:'fail', error:e.stack})
    throw e
  } finally {save()}
}
const shot = (page,name) => page.screenshot({path:path.join(out,name+'.png'),fullPage:true})
async function login(user) {
  const ctx = await browser.newContext({acceptDownloads:true, viewport:{width:1440,height:980}})
  await ctx.tracing.start({snapshots:true,screenshots:true})
  const p = await ctx.newPage()
  sessions.push({p,ctx,user})
  p.setDefaultTimeout(15000)
  p.on('pageerror', e=>errors.push(e.message))
  p.on('response', r=>{if(r.status()>=500) errors.push(r.url())})
  await p.goto(url+'/login')
  await p.getByPlaceholder('用户名').fill(user)
  await p.getByPlaceholder('密码').fill('LocalAudit123!')
  await p.getByRole('button',{name:/登\s*录/}).click()
  await p.waitForURL(u=>u.pathname!='/login')
  return p
}
async function api(p,route) {
  return p.evaluate(async route=>{
    const r=await fetch('/api/export/'+route,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}})
    return {status:r.status, data:r.headers.get('content-type')?.includes('json')?await r.json():(await r.blob()).size}
  }, route)
}
const row = (p,id) => p.locator('tr[data-row-key="'+id+'"]')
const jobs = async p => (await api(p,'jobs')).data.data
async function select(p,control,text) {
  await control.locator('.ant-select-selector').click()
  await p.locator('.ant-select-dropdown:visible .ant-select-item-option-content').getByText(text,{exact:true}).or(
    p.locator('.ant-select-dropdown:visible .ant-select-item-option-content').filter({hasText:new RegExp('^'+text+'$')})
  ).first().click()
  await p.keyboard.press('Escape')
}
async function create(week) {
  await admin.goto(url+'/export')
  if(week) {
    await select(admin,admin.locator('.ant-select').first(),'周度')
    const input=admin.getByRole('combobox',{name:'周次',exact:true})
    await input.fill('2027W01')
    await admin.locator('.ant-select-dropdown:visible').getByText('2027W01',{exact:true}).click()
  }
  for(const [label,text] of [['选择月度', week?'202612':'202611'],['选择品类','监控摄像头'],['选择平台','京东']]){
    await select(admin,admin.locator('.ant-select').filter({hasText:label}),text)
  }
  const response = admin.waitForResponse(r=>r.url().endsWith('/api/export')&&r.request().method()==='POST')
  await admin.getByRole('button',{name:'提交导出任务'}).click()
  const res=await response
  assert.equal(res.status(),200)
  const id=(await res.json()).job_id
  await row(admin,id).getByText('已完成').waitFor()
  const job=(await api(admin,'jobs/'+id)).data
  assert.deepEqual(job.downloaders,[])
  const scope=(week?'202612｜周度 2027W01':'202611｜月度')+'｜监控摄像头｜京东'
  await row(admin,id).getByText(scope,{exact:true}).waitFor()
  return job
}
async function download(p,button,file) {
  const [d]=await Promise.all([p.waitForEvent('download',{timeout:45000}),button.click()])
  await d.saveAs(path.join(out,file+'.xlsx'))
  return d.suggestedFilename()
}
const getFile=(p,id,file)=>download(p,row(p,id).getByRole('button',{name:/下\s*载/}),file)
;(async()=>{
  browser=await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
  admin=await login('audit_admin')
  await test('旧任务、组合筛选、缺失来源与失败提示', async()=>{
    await admin.goto(url+'/export')
    await row(admin,1).getByText('202611｜月度｜监控摄像头｜京东').waitFor()
    await row(admin,1).getByText('清洗任务 #'+ids.jobs.done).waitFor()
    await row(admin,2).getByText('范围未记录').waitFor()
    await row(admin,2).getByText('查看错误').hover()
    await admin.getByText('来源已清理').waitFor()
    await row(admin,3).getByText('202609、202610｜月度｜智能平板｜京东、天猫').waitFor()
    for(const [id,code,text] of [[1,409,'该历史文件包含未完成数据'],[3,404,'文件已被清理']]){
      const response=admin.waitForResponse(r=>r.url().includes('/export/download/'))
      await row(admin,id).getByRole('button',{name:/下\s*载/}).click()
      assert.equal((await response).status(),code)
      await admin.getByText(text,{exact:false}).first().waitFor()
    }
    assert((await jobs(admin)).every(j=>j.downloaders.length===0))
    await shot(admin,'legacy')
    return [409,404]
  })
  await test('按月提交后未下载，查看详情不记名',async()=>{
    monthly=await create(false)
    return {id:monthly.id,status:monthly.status,downloaders:monthly.downloaders}
  })
  await test('文件和详情要求登录、成品目录及品类权限',async()=>{
    for(const route of ['jobs','jobs/'+monthly.id,'download/'+monthly.token]){
      assert.equal((await admin.request.get(url+'/api/export/'+route)).status(),401)
    }
    for(const user of ['audit_no_product','audit_no_category']){
      const p=await login(user)
      for(const route of ['jobs/'+monthly.id,'jobs?clean_job_id='+ids.jobs.done,'download/'+monthly.token]){
        assert.equal((await api(p,route)).status,403)
      }
      if(user==='audit_no_category'){
        await p.goto(url+'/export')
        await row(p,3).waitFor()
        assert.deepEqual((await jobs(p)).map(j=>j.id),[3])
        await shot(p,'category-only')
      } else assert.equal((await api(p,'jobs')).status,403)
    }
    assert.deepEqual((await api(admin,'jobs/'+monthly.id)).data.downloaders,[])
    return {anonymous:401,denied:403,downloaders:[]}
  })
  await test('不同账号同时下载、重复下载去重，名单刷新与跨任务隔离',async()=>{
    limited=await login('audit_limited')
    await limited.goto(url+'/export')
    await row(limited,monthly.id).waitFor()
    assert.equal(await row(limited,3).count(),0)
    const names=await Promise.all([getFile(admin,monthly.id,'admin'),getFile(limited,monthly.id,'limited')])
    assert.deepEqual(names,[monthly.filename,monthly.filename])
    await getFile(admin,monthly.id,'again')
    await row(admin,monthly.id).getByText(/李明、王芳|王芳、李明/).waitFor()
    await limited.getByRole('button',{name:/刷\s*新/}).click()
    await row(limited,monthly.id).getByText(/李明、王芳|王芳、李明/).waitFor()
    const users=(await api(limited,'jobs/'+monthly.id)).data.downloaders
    assert.deepEqual(users.sort(),['李明','王芳'].sort())
    assert.deepEqual((await api(admin,'jobs/1')).data.downloaders,[])
    await shot(limited,'readers')
    return {names,users}
  })
  await test('周度年周导出与仅同账号并发首下载',async()=>{
    const job=await create(true)
    const responses=await Promise.all([api(limited,'download/'+job.token),api(limited,'download/'+job.token)])
    assert(responses.every(r=>r.status===200 && r.data>100))
    assert.deepEqual((await api(admin,'jobs/'+job.id)).data.downloaders,['王芳'])
    await getFile(admin,job.id,'week')
    await row(admin,job.id).getByText('王芳、李明').waitFor()
    return {job:job.id,week:job.weeks,bytes:responses[0].data}
  })
  for(const [route,button,file] of [['/match?job_id=',/导\s*出$/,'match'],['/brand-clean?clean_job_id=',/导出全部数据/,'brand']]){
    await test(file+' 自动下载与历史可见范围',async()=>{
      await limited.goto(url+route+ids.jobs.done)
      const name=await download(limited,limited.getByRole('button',{name:button}),file)
      const job=(await jobs(limited))[0]
      assert.equal(job.filename,name)
      assert.equal(job.clean_job_id,ids.jobs.done)
      assert.deepEqual(job.downloaders,['王芳'])
      await limited.goto(url+'/export')
      await row(limited,job.id).getByText('202611｜月度｜监控摄像头｜京东').waitFor()
      return {name,job:job.id}
    })
  }
  await test('刷新和窄屏可读性',async()=>{
    await admin.goto(url+'/export')
    await row(admin,7).getByText('王芳').waitFor()
    await shot(admin,'history')
    await admin.setViewportSize({width:1050,height:950})
    const cells = row(admin,monthly.id).locator('td')
    const readers = await cells.nth(3).boundingBox()
    const actions = await cells.nth(4).boundingBox()
    assert(readers.x + readers.width <= actions.x + 1, '下载人列不能被固定操作列遮挡')
    await shot(admin,'narrow')
    assert.equal(await admin.locator('tr[data-row-key]').count(),7)
    return {rows:7}
  })
  await test('手册站内检索及下载逐字核对',async()=>{
    await admin.goto(url+'/manual')
    await admin.getByRole('textbox',{name:'搜索使用手册'}).fill('下载人')
    await admin.getByText('在导出历史查看范围和下载人',{exact:true}).waitFor()
    const [d]=await Promise.all([admin.waitForEvent('download'),admin.getByRole('button',{name:/下载完整手册/}).click()])
    const dest=path.join(out,'manual.md')
    await d.saveAs(dest)
    assert.equal(fs.readFileSync(dest,'utf8'),fs.readFileSync(path.join(process.env.QA_SOURCE_ROOT,'docs/使用手册.md'),'utf8'))
    await shot(admin,'manual')
    assert.deepEqual(errors,[])
    return {manualExact:true}
  })
})().catch(async e=>{
  console.error(e)
  for(const {p,user} of sessions) await shot(p,'failure-'+user).catch(()=>{})
  process.exitCode=1
}).finally(async()=>{
  save()
  for(const {ctx,user} of sessions){
    await ctx.tracing.stop({path:path.join(out,'trace-'+user+'.zip')})
    await ctx.close()
  }
  if(browser)await browser.close()
})
