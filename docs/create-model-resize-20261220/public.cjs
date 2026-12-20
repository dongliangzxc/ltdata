const { chromium } = require(process.env.QA_PLAYWRIGHT || '/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const { createHash } = require('node:crypto')
const out = process.env.QA_OUTPUT_DIR
async function check(browser, host, label) {
  const ctx = await browser.newContext()
  await ctx.route('**/*',route=>{
    const req=route.request()
    if(req.method()!=='GET'||new URL(req.url()).origin!==host) return route.abort()
    return route.continue()
  })
  const p = await ctx.newPage()
  const errors = []
  const responses = new Map()
  p.on('pageerror', e => errors.push(e.message))
  p.on('response', r => {
    if (r.status() >= 500) errors.push(r.status())
    responses.set(r.url(),r)
  })
  try {
    await p.goto(host+'/login', { timeout:90000, waitUntil:'domcontentloaded' })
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
        for(const term of ['筛选总销量','已选销量','勾选20条时只合计这20条',...(process.env.QA_PREFLIGHT ? [] : ['品牌下拉只显示当前品类的品牌名称','如何调整新建型号弹窗宽度？','调整表单和商品图片宽度','拖动左边缘调整弹窗宽度','拖动右边缘调整弹窗宽度'])]) assert.ok(bytes.toString().includes(term),term)
      }
      if (/^assets\/index-.*\.css$/.test(name)) {
        for (const term of ['.model-resize-divider','.model-resize-left','.model-resize-right']) assert(bytes.toString().includes(term))
      }
      console.log(label,'verified',name)
    }
    for (const endpoint of ['/api/brands?category_code=vrar','/api/models?category_code=vrar']) {
      assert.equal((await ctx.request.get(host+endpoint)).status(),401,endpoint)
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
