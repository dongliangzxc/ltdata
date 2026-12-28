const {chromium} = require(process.env.QA_PLAYWRIGHT || '/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const out = process.env.QA_OUTPUT_DIR
const {url: base, ids} = JSON.parse(fs.readFileSync(path.join(out, 'environment.json')))
assert.ok(base.startsWith('http://127.0.0.1:'))
const report = {checks: [], errors: [], observed: []}
let browser, page
const contexts = []
const shot = name => page.screenshot({path:path.join(out, name+'.png'), fullPage:true})
const check = async (name, fn) => {
  const before = report.observed.length
  await fn()
  report.checks.push({name, values:report.observed.slice(before)})
  console.log('PASS', name)
}
async function login(username) {
  const ctx = await browser.newContext({viewport:{width:1800,height:1100}, acceptDownloads:true})
  contexts.push({ctx, username})
  await ctx.tracing.start({screenshots:true, snapshots:true})
  const p = await ctx.newPage()
  p.setDefaultTimeout(90000)
  p.on('pageerror', e => report.errors.push(e.message))
  p.on('response', r => {if (r.status() >= 500) report.errors.push(r.url())})
  await p.goto(base+'/login')
  await p.getByPlaceholder('用户名').fill(username)
  await p.getByPlaceholder('密码').fill('LocalAudit123!')
  await p.getByRole('button',{name:/登\s*录/}).click()
  await p.waitForURL(u=>u.pathname!=='/login')
  return p
}
async function api(url, p=page) {
  return p.evaluate(async url=>{
    const r=await fetch(url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}})
    return {status:r.status, data:await r.json()}
  },url)
}
const tab = name => page.getByRole('tab',{name:new RegExp('^'+name)}).click()
const row = index => page.locator('[data-review-id]').nth(index)
const button = (name, root=page) => root.getByRole('button',{name})
const modal = () => page.locator('.ant-modal:visible').last()
const waitCount = n => page.getByRole('tab',{name:new RegExp('^检查\\s*'+n+'$')}).waitFor()
const baseMatch='/api/match/'+ids.main_job
const settings=baseMatch+'/attribute-checks'
const editUrl='/api/match/items/'+ids.rows.main[0]+'/task-edit'
async function change(url,method,data,p=page) {
  return p.evaluate(async ({url,method,data}) => {
    const r=await fetch(url,{method, headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:JSON.stringify(data)})
    return {status:r.status,data:await r.json()}
  },{url,method,data})
}
async function choose(select, text) {
  await page.locator('.ant-select-dropdown:visible').first().waitFor({state:'hidden'})
  await select.locator('.ant-select-selector').click()
  await page.locator('.ant-select-dropdown:visible .ant-select-item-option').filter({hasText:text}).first().click()
}
async function run() {
  browser=await chromium.launch({executablePath:process.env.QA_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-gpu']})
  page=await login('lock_admin')
  await page.goto(base+'/match?job_id='+ids.main_job)
  const rules=()=>button('属性匹配设置').click()
  const close=()=>modal().locator('.ant-modal-close').click()
  await check('01 添加关联检查，多字段同时不符',async()=>{
    await rules()
    await modal().getByPlaceholder('规则名称').fill('掌静脉开锁校验')
    await button('添加检查项',modal()).click()
    const fields=['静脉','指静脉开锁','掌静脉开锁']
    for (let i=0;i<3;i++) {
      await choose(modal().locator('.ant-select:not(.ant-select-auto-complete)').nth(i),fields[i])
      const v=modal().getByPlaceholder('填写属性值').nth(i)
      await v.fill(['掌静脉','不支持','支持'][i])
      await v.press('Tab')
    }
    await shot('01-settings')
    await button('保存规则').click()
    await modal().getByText('掌静脉开锁校验',{exact:true}).waitFor()
    await button(/编\s*辑/,modal()).click()
    await modal().getByPlaceholder('规则名称').fill('掌静脉检查')
    await button('保存规则',modal()).click()
    await modal().getByText('掌静脉检查',{exact:true}).waitFor()
    await close()
    await waitCount(21)
    await tab('检查')
    await page.getByText(/属性检查未通过.*2 项/).waitFor()
    await shot('02-checks')
    assert.equal((await api(baseMatch+'/pending?status=checks')).data.total,21)
    await page.locator('.ant-pagination-item-2').first().click()
    await row(0).filter({hasText:'门锁样本-20'}).waitFor()
    await page.locator('.ant-pagination-item-1').first().click()
    await row(0).filter({hasText:'门锁样本-00'}).click()
    const search=page.getByPlaceholder('搜索宝贝名称')
    await search.fill('样本-00');await search.press('Enter')
    await waitCount(1)
    await search.fill('');await search.press('Enter')
    await waitCount(21)
    await row(0).click()
  })
  await check('02 跳转产品属性管理并核对型号',async()=>{
    const popup=page.waitForEvent('popup')
    await page.getByText('产品属性管理（共享型号）').click()
    const models=await popup
    await models.locator('tbody tr').filter({hasText:'LOCK-A'}).first().waitFor({timeout:60000})
    assert.equal(await models.getByPlaceholder('搜索型号/名称').inputValue(),'LOCK-A')
    // Exercise the shared management editor on the disposable model, then restore it.
    const editShared=async (finger,palm)=>{
      await models.locator('tbody tr').filter({hasText:'LOCK-A'}).first().locator('.anticon-edit').click()
      const form=models.locator('.ant-modal:visible')
      const fields=form.getByPlaceholder('规格名称*')
      await fields.nth(2).waitFor()
      const names=await fields.evaluateAll(inputs=>inputs.map(input=>input.value))
      for(const [name,value] of [['指静脉开锁',finger],['掌静脉开锁',palm]]){
        const index=names.indexOf(name)
        assert.ok(index>=0)
        await form.getByPlaceholder('规格值（多值逗号分隔）').nth(index).fill(value)
      }
      const saved=models.waitForResponse(r=>r.url().endsWith('/api/models/'+ids.model)&&r.request().method()==='PUT')
      await form.locator('.ant-modal-footer .ant-btn-primary').click()
      assert.equal((await saved).status(),200)
      await form.waitFor({state:'hidden'})
    }
    await editShared('不支持','不支持')
    await button('重新检查').click()
    await page.getByText(/属性检查未通过.*1 项/).waitFor()
    await shot('02-single-error')
    assert.equal((await api(baseMatch+'/summary')).data.checks,21)
    await editShared('不支持','支持')
    assert.equal((await api(baseMatch+'/summary')).data.checks,0)
    await editShared('支持','不支持')
    assert.equal((await api(baseMatch+'/summary')).data.checks,21)
    await models.close()
    await button('重新检查').click()
  })
  await check('03 暂存空争议，争议复核撤销',async()=>{
    await button('暂存争议').click()
    await modal().getByText(/争议原因（选填/).waitFor()
    await shot('03-dispute')
    await button('移入争议复核').click()
    await waitCount(20)
    await tab('争议复核')
    await page.getByText('未填写原因',{exact:true}).waitFor()
    await button(/撤\s*销/).click()
    await button(/撤\s*销/,page.locator('.ant-popconfirm')).click()
    await waitCount(21)
    await tab('检查')
    await row(0).filter({hasText:'门锁样本-00'}).click()
  })
  await check('04 仅改当月两项，过时版本冲突，再换另一条的型号',async()=>{
    const old=(await api(editUrl+'?model_id='+ids.model)).data
    await button(/^修\s*改$/).click()
    await modal().getByPlaceholder('指静脉开锁').fill('不支持')
    await button(/取\s*消/,modal()).click()
    await modal().waitFor({state:'hidden'})
    assert.deepEqual((await api(editUrl+'?model_id='+ids.model)).data,old)
    await button(/^修\s*改$/).click()
    await modal().getByPlaceholder('指静脉开锁').fill('不支持')
    await modal().getByPlaceholder('掌静脉开锁').fill('支持')
    await modal().getByPlaceholder('查找属性').click()
    await page.locator('.ant-select-dropdown:visible').first().waitFor({state:'hidden'})
    await shot('04-edit')
    await button('保存并确认').click()
    await waitCount(20)
    const stale=await change(editUrl,'PUT',{model_id:ids.model,version:old.version,specs:{}})
    assert.equal(stale.status,409)
    await row(0).filter({hasText:'门锁样本-01'}).click()
    await button(/^修\s*改$/).click()
    await choose(modal().locator('.ant-select').first(),'LOCK-B')
    await modal().locator('.ant-select-selection-item').filter({hasText:'LOCK-B'}).waitFor()
    await button('保存并确认').click()
    await waitCount(19)
    await tab('已人工确认')
    await shot('05-confirmed')
    const [download]=await Promise.all([page.waitForEvent('download',{timeout:120000}),page.locator('button').filter({hasText:/^导\s*出$/}).first().click()])
    await download.saveAs(path.join(out,'sample.xlsx'))
  })
  await check('05 跨年下月重匹配，隔月不沿用',async()=>{
    for (const job of [ids.next_job,ids.later_job]) {
      assert.equal((await change('/api/match/run','POST',{clean_job_id:job})).status,200)
      for(let i=0;i<180;i++){
        const state=(await api('/api/match/progress/'+job)).data
        if(state.status==='done')break
        assert.ok(!['failed','error'].includes(state.status), JSON.stringify(state))
        await page.waitForTimeout(400)
      }
      const summary=(await api('/api/match/'+job+'/summary')).data
      report.observed.push(summary)
      assert.equal(summary.matched,job===ids.next_job?2:0)
    }
    await page.goto(base+'/match?job_id='+ids.next_job)
    await page.getByText('上月修改命中',{exact:true}).first().waitFor()
    await shot('06-next')
    await page.goto(base+'/match-results?job_id='+ids.next_job+'&match_source=previous_edit')
    await page.locator('tbody tr').filter({hasText:'门锁样本-00'}).first().waitFor()
    await page.getByText('上月修改命中',{exact:true}).first().waitFor()
    await shot('06-source')
    await page.goto(base+'/url-mappings')
    await page.getByText(/人工禁用持续有效/).first().waitFor()
    await shot('06-mapping')
  })
  await check('06 受限分析师启停和删除规则，跨品类及无菜单拒绝',async()=>{
    page=await login('lock_limited')
    await page.goto(base+'/match?job_id='+ids.main_job)
    await waitCount(19)
    assert.equal((await api('/api/match/'+ids.hidden_job+'/attribute-checks')).status,404)
    assert.equal((await change('/api/match/'+ids.hidden_job+'/attribute-checks','POST',
      {name:'越权',condition_field:'静脉',condition_value:'掌静脉',requirements:{'指静脉开锁':'支持'}})).status,404)
    await rules()
    const toggle=page.locator('.ant-modal:visible').getByRole('switch')
    await toggle.click()
    await modal().locator('[role=switch][aria-checked=false]').waitFor()
    assert.equal((await api(baseMatch+'/summary')).data.checks,0)
    await toggle.click()
    await modal().locator('[role=switch][aria-checked=true]').waitFor()
    await button(/删\s*除/,modal()).click()
    await page.locator('.ant-popconfirm .ant-btn-primary').click()
    await modal().getByText(/暂无规则/).waitFor()
    await close()
    assert.equal((await api(baseMatch+'/summary')).data.checks,0)
    const denied=await login('lock_denied')
    assert.equal((await api(settings,denied)).status,403)
    assert.equal((await api(editUrl+'?model_id=1',denied)).status,403)
    assert.equal((await page.request.get(base+settings)).status(),401)
  })
  await check('07 手册搜索、正文及下载与生成版一致',async()=>{
    await page.goto(base+'/manual')
    await page.getByRole('textbox',{name:'搜索使用手册'}).fill('属性匹配设置')
    await page.getByText(/掌静脉开锁（AP）/).waitFor()
    await shot('07-manual')
    const [download]=await Promise.all([page.waitForEvent('download'), button(/下载完整手册/).click()])
    const file=path.join(out,'downloaded-manual.md')
    await download.saveAs(file)
    assert.deepEqual(fs.readFileSync(file),fs.readFileSync(path.resolve(__dirname,'../../docs/使用手册.md')))
  })
  assert.deepEqual(report.errors,[])
}
run().catch(async error=>{
  console.error(error)
  report.failure=error.stack
  process.exitCode=1
  if(page) {
    await shot('failure').catch(()=>{})
    fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText().catch(()=>''))
  }
}).finally(async()=>{
  fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2))
  for(const {ctx,username} of contexts) await ctx.tracing.stop({path:path.join(out,username+'.zip')})
  await browser?.close()
})
