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
        for(const term of ['筛选总销量','已选销量','多字段筛选与批量处理','原因多词','search_filters','已跨页全选','核对表导出不设商品条数或型号组数上限','仅选本页','all_matching']) assert.ok(bytes.toString().includes(term),term)
      }
      console.log(label,'verified',name)
    }
    for (const endpoint of ['/api/match/455/model-review','/api/match/455/model-review/batches','/api/match/455/pending', '/api/rules/filtered-items?clean_job_id=455']) {
      assert.equal((await ctx.request.get(host+endpoint)).status(),401,endpoint)
    }
    for (const endpoint of ['export', 'approve']) {
      const res=await ctx.request.post(host+'/api/match/455/model-review/'+endpoint,{data:{}})
      assert.equal(res.status(),401,endpoint)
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
