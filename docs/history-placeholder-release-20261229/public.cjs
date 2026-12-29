const { chromium } = require(process.env.QA_PLAYWRIGHT || '/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const out = process.env.O
async function check(browser, host, label) {
  const ctx = await browser.newContext()
  const p = await ctx.newPage()
  const errors = []
  const responses = new Map()
  p.on('pageerror', e => errors.push(e.message))
  p.on('response', r => {
    if (r.status() >= 500) errors.push(r.status())
    responses.set(r.url(),r)
  })
  try {
    await p.goto(host+'/login', { timeout:60000, waitUntil:'domcontentloaded' })
    await p.getByPlaceholder('用户名').waitFor({timeout:45000})
    await p.screenshot({path:path.join(out,label+'-login.png')})
    const manifest=JSON.parse(fs.readFileSync(path.join(out,'frontend-manifest.json')))
    for (const [name, digest] of Object.entries(manifest)) {
      const url=host+(name==='index.html'?'/login':'/'+name)
      const response=responses.get(url) || await ctx.request.get(url,{headers:{'Cache-Control':'no-cache'},timeout:45000})
      assert.equal(response.status(),200,name)
      const bytes=await response.body()
      assert.equal(createHash('sha256').update(bytes).digest('hex'),digest,name)
      if (/^assets\/index-.*\.js$/.test(name)) {
        for(const term of ["上月历史品牌参考","海外空净只有品牌","型号和型号码可留空","/historical/export/download/","链接核对","逐个商品检查四个月销量","/dispatch/link-check/options","销量环比从高到低","月报管理","拖拽设计与按月复用","/monthly-reports","修正优先","保存个人模板","属性匹配设置","上月修改命中","恢复共享值","掌静脉开锁（AP）","暂存争议","人工启用也只匹配上月",'在导出历史查看范围和下载人','范围未记录','清洗任务 #','downloaders','/export/download/','关联并选用','/brands/for-model','将保留原名称','系统立即追加品类','筛选总销量','已选销量','多字段筛选与批量处理','原因多词','清空搜索','search_filters','未更新明细','将仅更新','批量上传量价时如何定位问题行','9999999999.9999','calculated_sales_coefficient']) assert.ok(bytes.toString().includes(term),term)
      }
      console.log(label,'verified',name)
    }
    for (const endpoint of ['/api/historical/mappings','/api/historical/export/download/anonymous-check','/api/clean/jobs/1/brand-rows','/api/dispatch/link-check/options','/api/dispatch/link-check?month=202611','/api/monthly-reports/categories','/api/monthly-reports/lock/options','/api/monthly-reports/lock/runs/check/download','/api/match/1/attribute-checks','/api/match/items/1/task-edit?model_id=1','/api/export/download/unauthenticated-check','/api/export/jobs','/api/export/jobs/1','/api/match/reviewed','/api/match/reviewed/bulk-update-template']) {
      assert.equal((await ctx.request.get(host+endpoint)).status(),401,endpoint)
    }
    for (const route of ['/historical','/brand-clean','/manual','/dispatch']) {
    const dispatch = await ctx.request.get(host+route,{headers:{'Cache-Control':'no-cache'}})
    assert.equal(dispatch.status(),200)
    assert.equal(createHash('sha256').update(await dispatch.body()).digest('hex'),manifest['index.html'])
    }
    assert.deepEqual(errors,[])
    console.log(label,'PASS login, manual, assets and anonymous 401')
  } finally { await ctx.close() }
}
async function run(){
  const browser=await chromium.launch({executablePath:process.env.QA_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true})
  try{
    await check(browser,'https://data.runtotech.com','domain')
  }finally{ await browser.close() }
}
run().catch(e=>{console.error(e);process.exitCode=1})
