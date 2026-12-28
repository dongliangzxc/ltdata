const { chromium } = require(process.env.QA_PLAYWRIGHT || '/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const out = process.env.QA_OUTPUT_DIR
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
        for(const term of ['核对月份','2099-02','2026-13','暂无可核对的月份','清空月份后恢复最新可用月份','在导出历史查看范围和下载人']) assert.ok(bytes.toString().includes(term),term)
      }
      console.log(label,'verified',name)
    }
    for (const endpoint of ['/api/dispatch/rule-coverage?months=202611', '/api/rawdata/filters']) {
      assert.equal((await ctx.request.get(host+endpoint)).status(),401,endpoint)
    }
    const dispatch = await ctx.request.get(host+'/dispatch',{headers:{'Cache-Control':'no-cache'}})
    assert.equal(dispatch.status(),200)
    assert.equal(createHash('sha256').update(await dispatch.body()).digest('hex'),manifest['index.html'])
    assert.deepEqual(errors,[])
    console.log(label,'PASS login, manual, assets and anonymous 401')
  } finally { await ctx.close() }
}
async function run(){
  const browser=await chromium.launch({executablePath:process.env.QA_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,timeout:90000})
  try{
    await check(browser,'https://data.runtotech.com','domain')
  }finally{ await browser.close() }
}
run().catch(e=>{console.error(e);process.exitCode=1})
