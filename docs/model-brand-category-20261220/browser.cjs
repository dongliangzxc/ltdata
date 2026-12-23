const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const { chromium } = require(process.env.QA_PLAYWRIGHT || path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'))
const root = path.resolve(__dirname, '../..')
const out = process.env.QA_OUTPUT_DIR || path.join(root,'outputs/model-brand-category-20261220')
const {url, ids} = JSON.parse(fs.readFileSync(path.join(out,'environment.json')))
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
const results = {checks:[], requests:[], errors:[]}
let page, browser
const contexts = []
const shot = name => page.screenshot({path:path.join(out,name+'.png'), animations:'disabled'})
const modal = () => page.getByRole('dialog',{name:'新建型号',exact:true})
const field = name => modal().getByLabel(name,{exact:true})
const button = () => modal().locator('.ant-modal-footer button.ant-btn-primary')
const dropdown = () => page.locator('.ant-select-dropdown:visible:not(.ant-slide-up-leave)')
const select = name => field(name).locator('xpath=ancestor::div[contains(@class,"ant-select-selector")]')
const brand = () => field('品牌')
const pick = async (name,value) => {
  await select(name).click()
  await dropdown().getByText(value,{exact:true}).click()
  await page.locator('.ant-select-dropdown:visible').waitFor({state:'hidden'})
}
const category = value => pick('品类',value)
const cancel = async () => {
  await modal().locator('.ant-modal-close').click()
  await modal().waitFor({state:'hidden'})
}
const api = (endpoint, data) => page.evaluate(async ({endpoint,data}) => {
  const response = await fetch('/api/'+endpoint,{headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},
    method:data?'POST':'GET',body:JSON.stringify(data)})
  return {status:response.status,body:await response.json()}
},{endpoint,data})
const detail = async row => (await api('match/items/'+row.id+'/review-detail')).body
const waitPost = endpoint => page.waitForResponse(r=>new URL(r.url()).pathname==='/api/'+endpoint && r.request().method()==='POST')
const open = async () => {
  await page.goto(url+'/models')
  await page.getByRole('button',{name:/新增型号/}).click()
  await modal().waitFor()
}
const task = async (job,tab) => {
  await page.goto(url+'/match?job_id='+ids[job].job)
  await page.getByRole('tab',{name:new RegExp('^'+tab)}).click()
}
const single = async () => {
  await task('xr','已匹配')
  await page.getByText(ids.xr.rows[0].title,{exact:true}).first().click()
  await page.getByRole('button',{name:/新建型号/}).click()
  await field('产品类型').waitFor()
  await modal().getByText('商品图片',{exact:true}).waitFor()
}
async function login(user) {
  const context = await browser.newContext({viewport:{width:1620,height:1040}})
  contexts.push({context,user})
  await context.tracing.start({screenshots:true,snapshots:true})
  page = await context.newPage()
  page.setDefaultTimeout(20000)
  page.on('pageerror', error=>results.errors.push(error.message))
  page.on('response', r=>{
    if(r.status()>=500) results.errors.push(r.url())
    const u = new URL(r.url())
    if(u.pathname==='/api/brands' && r.request().method()==='GET')
      results.requests.push({user,...Object.fromEntries(u.searchParams),status:r.status()})
  })
  await page.goto(url+'/login')
  await page.getByPlaceholder('用户名').fill(user)
  await page.getByPlaceholder('密码').fill('LocalAudit123!')
  await page.getByRole('button',{name:/登\s*录/}).click()
  await page.waitForURL(u=>u.pathname!='/login')
}
async function check(name, fn) {
  console.log('RUN',name)
  const record = {name}
  results.checks.push(record)
  record.evidence = await fn()
  record.passed = true
  console.log('PASS',name)
}
async function search(category,keyword,number=1) {
  const response = page.waitForResponse(r=>{
    const u = new URL(r.url())
    return u.pathname==='/api/brands' && (u.searchParams.get('keyword')||'')===keyword &&
      u.searchParams.get('page')===String(number)
  })
  await brand().fill(keyword)
  const r = await response
  assert.equal(new URL(r.url()).searchParams.get('category_code'),category)
  assert.equal(r.status(),200)
  const data = await r.json()
  assert(data.items.every(item=>item.category_codes.includes(category)))
  return data.items.map(item=>item.brand_code)
}
async function options(names) {
  await dropdown().waitFor()
  const items = dropdown().locator('.ant-select-item-option-content')
  if(names.length) await dropdown().getByText(names[0],{exact:true}).waitFor()
  else await dropdown().locator('.ant-empty').waitFor()
  await page.waitForFunction(n => Array.from(document.querySelectorAll('.ant-select-dropdown')).some(el =>
    el.getBoundingClientRect().height && el.querySelectorAll('.ant-select-item-option-content').length === n), names.length)
  assert.deepEqual((await items.allTextContents()).sort(),names.slice().sort())
}
async function save(code,brandCode,categoryCode,status=200) {
  await field('型号码').fill(code)
  const wait = waitPost('models')
  await button().click()
  const response = await wait
  assert.equal(response.status(),status)
  const body = response.request().postDataJSON()
  assert.equal(body.category_code,categoryCode)
  assert.equal(body.brand_code,brandCode)
  if(status===200) await modal().waitFor({state:'hidden'})
  return response.json()
}
async function run() {
  await login('audit_admin')
  const xr = ['验收品牌','存量眼镜','NO_NAME','飞利浦']
  await check('B1 已匹配商品按固定品类检索',async()=>{
    await single()
    await select('品牌').click()
    await options(xr)
    assert.deepEqual(await search('vrar','飞利浦'),['XR_PH'])
    await options(['飞利浦'])
    assert.equal(await dropdown().locator('.ant-select-item-option').getAttribute('title'),'XR_PH')
    await shot('01-xr')
    assert.deepEqual(await search('vrar','TAB_PH'),[])
    await options([])
    assert.deepEqual(await search('vrar','XR_PH'),['XR_PH'])
    await search('vrar','')
    await options(xr)
    await brand().press('Escape')
    await cancel()
    assert.equal((await detail(ids.xr.rows[0])).match_status,'matched')
    return xr
  })
  await check('B2 手动选品类、切换、空品类及清空',async()=>{
    const count = results.requests.length
    await open()
    assert(await brand().isDisabled())
    assert(await modal().getByRole('button',{name:/新建品牌/}).isDisabled())
    assert.equal(results.requests.length,count)
    await category('智能平板（tablet）')
    await pick('品牌','飞利浦')
    await field('产品系列').fill('旧系列')
    await field('处理器').fill('旧处理器')
    await category('Case（headphone_case）')
    await field('alien_case').fill('ok')
    assert.equal(await field('产品系列').count(),0)
    assert.equal(await field('处理器').count(),0)
    await select('品牌').click()
    await options([])
    await brand().press('Escape')
    await button().click()
    await modal().getByText('请先选择或新建品牌',{exact:true}).waitFor()
    await category('耳机（headphone）')
    await pick('品牌','音频专用')
    const control = modal().locator('.ant-select').filter({has:page.locator('#category_code')})
    await control.hover()
    await control.locator('.ant-select-clear').click()
    assert(await brand().isDisabled())
    // The disabled selector can render before React clears its old selection and options.
    await modal().getByText('音频专用').first().waitFor({state:'detached',timeout:5000})
    assert.equal(await modal().getByText('音频专用').count(),0)
    await cancel()
  })
  await check('B3 延迟切换、关闭重开及中断后重试',async()=>{
    const pattern = '**/api/brands?**'
    for(const reopen of [false,true]) {
      await open()
      let release, mark
      const blocked = new Promise(resolve=>mark=resolve)
      const gate = new Promise(resolve=>release=resolve)
      await page.route(pattern,async route=>{mark();await gate;await route.continue()},{times:1})
      await category('智能平板（tablet）')
      await blocked
      if(reopen) {await cancel();await page.getByRole('button',{name:/新增型号/}).click()}
      await category('耳机（headphone）')
      await field('wearing_type').waitFor()
      const old = page.waitForResponse(r=>r.url().includes('/api/brands?category_code=tablet'))
      release()
      await (await old).finished()
      await page.waitForLoadState('networkidle')
      await select('品牌').click()
      await options(['验收品牌','音频专用'])
      await brand().press('Escape')
      await cancel()
    }
    await open()
    await page.route(pattern,route=>route.abort('failed'),{times:1})
    const failed = page.waitForEvent('requestfailed',r=>r.url().includes('/api/brands?'))
    await category('耳机（headphone）')
    await failed
    await field('wearing_type').waitFor()
    await select('品牌').click()
    await options([])
    assert.deepEqual(await search('headphone','音频'),['AUDIO'])
    await options(['音频专用'])
    await brand().press('Escape')
    await cancel()
  })
  await check('B4 超过2000条的分页、保存和重复冲突',async()=>{
    for(const status of [200,409]) {
      await open()
      await category('No fields（empty）')
      await select('品牌').click()
      if(status===200) {
        assert.deepEqual(await search('empty','跨页品牌',2),['PAGE2000'])
        await dropdown().getByText('跨页品牌0000',{exact:true}).waitFor()
        assert.deepEqual(results.requests.filter(r=>r.keyword==='跨页品牌').map(r=>[r.category_code,r.page]),[['empty','1'],['empty','2']])
      }
      assert.deepEqual(await search('empty','跨页品牌2000'),['PAGE2000'])
      await dropdown().getByText('跨页品牌2000',{exact:true}).click()
      await save('QA-LAST','PAGE2000','empty',status)
      if(status===409) {
        assert.equal(await field('型号码').inputValue(),'QA-LAST')
        await modal().getByText('跨页品牌2000',{exact:true}).waitFor()
        await cancel()
      }
    }
  })
  await check('B5 新建品牌回填、搜索与保存后品类归属',async()=>{
    await open()
    await category('智能平板（tablet）')
    await field('产品系列').fill('系列一')
    const add = modal().getByRole('button',{name:/新建品牌/})
    const bm = page.getByRole('dialog',{name:'新建品牌',exact:true})
    await add.click()
    await bm.locator('#brand_code').fill('DISCARD')
    await bm.locator('.ant-modal-close').click()
    await bm.waitFor({state:'hidden'})
    assert.equal(await field('产品系列').inputValue(),'系列一')
    await add.click()
    assert.equal(await bm.locator('#brand_code').inputValue(),'')
    await bm.locator('#brand_code').fill('INLINE')
    await bm.getByLabel('品牌名称',{exact:true}).fill('新增品牌')
    const wait = waitPost('brands/for-model')
    await bm.locator('.ant-modal-footer button.ant-btn-primary').click()
    assert.equal((await wait).status(),200)
    await bm.waitFor({state:'hidden'})
    await modal().getByText('新增品牌',{exact:true}).waitFor()
    await select('品牌').click()
    await search('tablet','飞利浦')
    await options(['飞利浦'])
    await search('tablet','')
    await options(['新增品牌','验收品牌','飞利浦'])
    await dropdown().getByText('新增品牌',{exact:true}).click()
    await field('屏幕尺寸').fill('11')
    await field('处理器').fill('芯片')
    await shot('05-inline')
    const result = await save('QA-INLINE','INLINE','tablet')
    assert.equal(result.series,'系列一')
    await open()
    await category('智能平板（tablet）')
    await pick('品牌','新增品牌')
    await category('XR和智能眼镜（vrar）')
    await field('产品类型').waitFor()
    await select('品牌').click()
    await options(xr)
    await brand().press('Escape')
    await cancel()
    return result.id
  })
  await check('B6 已匹配商品选用存量品牌、补属性并确认',async()=>{
    await single()
    await button().click()
    await modal().getByText('请先选择或新建品牌',{exact:true}).waitFor()
    assert.deepEqual(await modal().locator('label.ant-form-item-required').allTextContents(), ['品牌'])
    await pick('品牌','存量眼镜')
    await field('产品类型').fill('眼镜')
    const model = await save('QA-SINGLE','HISTORY','vrar')
    assert.equal(model.attributes_complete,true)
    const row = ids.xr.rows[0]
    const response = page.waitForResponse(r=>r.url().includes('/api/match/confirm/'+row.id)&&r.request().method()==='PUT')
    await page.getByRole('button',{name:'选用并完成',exact:true}).click()
    assert.equal((await response).status(),200)
    const saved = await detail(row)
    assert.equal(saved.match_status,'confirmed')
    assert.equal(saved.model_id,model.id)
    return model.id
  })
  await check('B7 一键确认和失效重指定',async()=>{
    await task('main','待确认')
    await page.locator('.ant-list-item input[type=checkbox]').first().check()
    await page.getByRole('button',{name:/一键确认/}).click()
    const create = page.getByRole('dialog').getByRole('button',{name:/新建型号/})
    await create.click()
    await field('处理器').waitFor()
    await page.waitForLoadState('networkidle')
    await select('品牌').click()
    assert.deepEqual(await search('tablet','飞利浦'),['TAB_PH'])
    await dropdown().getByText('飞利浦',{exact:true}).click()
    await field('产品系列').fill('批量系列')
    await modal().getByText('只补型号',{exact:true}).click()
    const m = await save('QA-BATCH','TAB_PH','tablet')
    await page.getByRole('dialog').locator('.ant-select-selection-item').filter({hasText:'QA-BATCH'}).waitFor()
    await shot('07-batch')
    await page.getByRole('dialog').locator('.ant-modal-close').click()
    await task('busy','型号失效')
    await page.getByRole('button',{name:'批量重新指定型号',exact:true}).click()
    await create.click()
    await field('处理器').waitFor()
    await page.waitForLoadState('networkidle')
    await select('品牌').click()
    await options(['新增品牌','验收品牌','飞利浦'])
    assert.deepEqual(await search('tablet','飞利浦'),['TAB_PH'])
    await brand().press('Escape')
    await cancel()
    await page.getByRole('dialog').locator('.ant-modal-close').click()
    assert.equal((await detail(ids.busy.rows[0])).model_id,999999)
    return m.id
  })
  await check('B8 型号视图分组新建并保存待核对',async()=>{
    const item = ids.headphone.rows[2]
    await page.goto(url+'/match?job_id='+ids.headphone.job+'&view=models')
    const row = page.locator('.ant-table-tbody > tr[data-row-key]').filter({hasText:item.title}).first()
    await row.getByRole('button',{name:/^(选择型号|更换型号)$/}).click()
    await page.getByRole('dialog').getByRole('button',{name:/新建型号/}).click()
    await field("wearing_type").waitFor()
    await page.waitForLoadState("networkidle")
    await pick('品牌','音频专用')
    await field('wearing_type').fill('old')
    await modal().getByText('只补型号',{exact:true}).click()
    await modal().getByText('补型号并补属性',{exact:true}).click()
    assert.equal(await field('wearing_type').inputValue(),'')
    await modal().getByText('只补型号',{exact:true}).click()
    const model = await save('QA-DEFER','AUDIO','headphone')
    assert.equal(model.attributes_complete,false)
    assert.equal((await detail(item)).match_status,'pending')
    const assigned = page.waitForResponse(r=>r.url().includes('/assign')&&r.request().method()==='POST')
    await page.getByRole('button',{name:'保存型号，待核对',exact:true}).click()
    assert.equal((await assigned).status(),200)
    const saved = await detail(item)
    assert.equal(saved.model_id,model.id)
    assert.equal(saved.match_status,'model_pending')
    return model.id
  })
  await check('B9 受限与匿名账号',async()=>{
    const admin = page
    await login('audit_headphone')
    await open()
    await select('品类').click()
    await options(['耳机（headphone）'])
    await dropdown().getByText('耳机（headphone）',{exact:true}).click()
    await field('wearing_type').waitFor()
    await select('品牌').click()
    await options(['音频专用','验收品牌'])
    await shot('09-limited')
    assert.deepEqual(await search('headphone','飞利浦'),[])
    await options([])
    assert.equal((await api('models',{brand_code:'TAB_PH',model_code:'FORBIDDEN',category_code:'tablet'})).status,403)
    await login('audit_none')
    assert.equal((await api('models',{brand_code:'TAB_PH',model_code:'DENIED',category_code:'tablet'})).status,403)
    assert.equal((await page.request.get(url+'/api/brands?category_code=tablet')).status(),401)
    page = admin
    return [403,403,401]
  })
  await check('B10 手册检索与全文下载',async()=>{
    await page.goto(url+'/manual')
    await page.getByRole('textbox',{name:'搜索使用手册'}).fill('只显示当前品类的品牌名称')
    await page.locator('#models').getByText('新建型号时为什么搜不到品牌？',{exact:true}).scrollIntoViewIfNeeded()
    await shot('10-manual')
    const wait = page.waitForEvent('download')
    await page.getByRole('button',{name:'下载完整手册'}).click()
    await (await wait).saveAs(path.join(out,'manual.md'))
    assert(fs.readFileSync(path.join(out,'manual.md')).equals(fs.readFileSync(path.join(root,'docs/使用手册.md'))))
  })

}
;(async()=>{
  browser = await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,timeout:60000})
  try {
    await run()
    assert.deepEqual(results.errors,[])
    assert(results.requests.every(r=>r.category_code))
  } catch(error) {
    results.failure = error.stack
    if(page) await shot('failure')
    throw error
  } finally {
    fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(results,null,2))
    for(const {context,user} of contexts) {
      await context.tracing.stop({path:path.join(out,user+'.zip')})
      await context.close()
    }
    await browser.close()
  }
})().catch(e=>{console.error(e);process.exitCode=1})
