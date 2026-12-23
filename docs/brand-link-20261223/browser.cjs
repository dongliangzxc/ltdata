const path = require('node:path')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const { chromium } = require(process.env.QA_PLAYWRIGHT || path.join(require('node:os').homedir(),'.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'))
const root = path.resolve(__dirname, '../..')
const out = process.env.QA_OUTPUT_DIR || path.join(root,'outputs/brand-link-20261223/links')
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
  const pathName='brands/for-model'
  const form=()=>page.getByRole('dialog',{name:'新建品牌',exact:true})
  const confirm=()=>page.getByRole('dialog',{name:'关联已有品牌',exact:true})
  const primary=dialog=>dialog.locator('.ant-modal-footer button.ant-btn-primary')
  async function request(dialog,endpoint=pathName,status=200){
    const wait=waitPost(endpoint)
    await primary(dialog).click()
    const response=await wait
    assert.equal(response.status(),status)
    return response.json()
  }
  async function preview(target,action='confirm'){
    await modal().getByRole('button',{name:/新建品牌/}).click()
    await form().locator('#brand_code').fill(' TLXT ')
    await form().locator('#brand_name').fill('错误名称')
    await form().locator('#alias_name').fill('错误别名')
    const result=await request(form())
    assert.equal(result.action,action)
    assert.equal(result.category_name,target)
    assert.equal(result.brand_name,'原有名称')
    if(action==='confirm'){
      await confirm().getByText('已有品牌名称：原有名称').waitFor()
      await confirm().getByText(new RegExp('是否关联到.*'+target)).waitFor()
      assert.equal(await confirm().locator('#brand_code:visible').count(),0)
    }
    return result
  }
  async function linked(){
    assert.equal((await request(confirm())).action,'linked')
    await confirm().waitFor({state:'hidden'})
    await modal().getByText('原有名称',{exact:true}).first().waitFor()
  }
  await check('L1 笔记本中搜不到同码，取消不关联',async()=>{
    await open()
    await category('笔记本（laptop）')
    await field('型号码').fill('KEEP')
    await select('品牌').click()
    assert.deepEqual(await search('laptop','TLXT'),[])
    await options([])
    await brand().press('Escape')
    await preview('笔记本')
    await shot('01-confirm')
    await confirm().locator('.ant-modal-footer button:not(.ant-btn-primary)').click()
    await confirm().waitFor({state:'hidden'})
    assert.equal(await field('型号码').inputValue(),'KEEP')
    assert.equal((await api('brands?category_code=laptop&keyword=TLXT')).body.total,0)
  })
  await check('L2 网络中断、重试、回填及取消型号',async()=>{
    await preview('笔记本')
    await page.route('**/api/brands/for-model',r=>r.abort(),{times:1})
    const failed=page.waitForEvent('requestfailed',r=>r.url().endsWith(pathName))
    await primary(confirm()).click()
    await failed
    await page.getByText('Network Error',{exact:true}).waitFor()
    assert.equal((await api('brands?category_code=laptop&keyword=TLXT')).body.total,0)
    await linked()
    assert.equal(await field('型号码').inputValue(),'KEEP')
    await page.getByText('Network Error',{exact:true}).waitFor({state:'hidden'})
    await shot('02-linked')
    await cancel()
    await open()
    await category('笔记本（laptop）')
    await select('品牌').click()
    assert.deepEqual(await search('laptop','TLXT'),['TLXT'])
    await dropdown().getByText('原有名称',{exact:true}).click()
  })
  await check('L3 同品类直接选中，保存型号',async()=>{
    await preview('笔记本','selected')
    await form().waitFor({state:'hidden'})
    const model=await save('QA-LINK','TLXT','laptop')
    assert.equal(model.brand_name,'原有名称')
    return model.id
  })
  await check('L5 固定任务确认后取消，跨任务不串品牌',async()=>{
    await single()
    await preview('XR和智能眼镜')
    await shot('05-task')
    await linked()
    await cancel()
    assert.equal((await detail(ids.xr.rows[0])).match_status,'matched')
    await open()
    await category('智能平板（tablet）')
    await select('品牌').click()
    assert.deepEqual(await search('tablet','TLXT'),[])
    await brand().press('Escape')
    await cancel()
  })
  await check('L6 品牌管理新建、重复，品牌清洗不关联，别名冲突拦截',async()=>{
    for(const route of ['/brands','/brand-clean?clean_job_id='+ids.main.job]){
      await page.goto(url+route)
      await page.getByRole('button',{name:/新建品牌/}).first().click()
      await form().locator('#brand_code').fill('TLXT')
      assert.match((await request(form(),'brands',409)).detail,/品牌已存在/)
      assert.equal(await confirm().count(),0)
      await form().locator('#brand_code').fill(route==='/brands'?'MGMT':'CLEAN')
      await request(form(),'brands',201)
      await form().waitFor({state:'hidden'})
    }
    await open()
    await category('笔记本（laptop）')
    await modal().getByRole('button',{name:/新建品牌/}).click()
    await form().locator('#brand_code').fill('CONFLICT')
    await form().locator('#alias_name').fill('旧写法')
    assert.match((await request(form(),pathName,409)).detail,/已属于品牌/)
    assert.equal(await confirm().count(),0)
  })
  await check('L7 手册检索与下载',async()=>{
    await page.goto(url+'/manual')
    await page.getByRole('textbox',{name:'搜索使用手册'}).fill('关联并选用')
    await page.locator('#models').getByText(/系统立即追加品类/).first().scrollIntoViewIfNeeded()
    await shot('07-manual')
    const wait=page.waitForEvent('download')
    await page.getByRole('button',{name:'下载完整手册'}).click()
    await (await wait).saveAs(path.join(out,'manual.md'))
  })
  await check('L4 受限用户并发确认、越权、匿名及无模块',async()=>{
    await login('audit_headphone')
    await open()
    await category('耳机（headphone）')
    const existing=await preview('耳机')
    assert(!('category_codes' in existing))
    const payload={category_code:'headphone',brand_code:'TLXT',brand_name:'原有名称',confirm_brand_id:existing.brand_id}
    assert.equal((await api(pathName,{...payload,category_code:'tablet'})).status,403)
    const race=await Promise.all([api(pathName,payload),api(pathName,payload)])
    for(const r of race) assert.equal(r.status,200)
    assert.equal((await request(confirm())).action,'selected')
    await modal().getByText('原有名称',{exact:true}).first().waitFor()
    await login('audit_none')
    assert.equal((await api(pathName,{...payload,category_code:'tablet'})).status,403)
    assert.equal((await page.request.post(url+'/api/'+pathName,{data:payload})).status(),401)
    return {race:race.map(r=>r.body.action),denied:[403,403,401]}
  })


}
;(async()=>{
  browser = await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,timeout:60000})
  try {
    await run()
    assert.deepEqual(results.errors,[])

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
