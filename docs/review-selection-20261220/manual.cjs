// Verify the live local test entry after any concurrent changes to other manual chapters.
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict')
const { chromium } = require(process.env.QA_PLAYWRIGHT || '/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const out = process.env.QA_OUTPUT_DIR
const {url,ids} = JSON.parse(fs.readFileSync(path.join(out,'interactive/environment.json')))
assert.ok(url.startsWith('http://127.0.0.1:'))
async function run() {
  const dir = path.join(out,'latest')
  fs.mkdirSync(dir,{recursive:true})
  const browser = await chromium.launch({headless:true,executablePath:process.env.QA_CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',args:['--disable-gpu','--disable-software-rasterizer','--num-raster-threads=1'],timeout:180000})
  const ctx = await browser.newContext({viewport:{width:1688,height:1000},acceptDownloads:true})
  await ctx.tracing.start({snapshots:true})
  try {
    const page = await ctx.newPage(), errors = []
    page.setDefaultTimeout(90000)
    page.on('pageerror',e=>errors.push(e.message))
    page.on('response',r=>{if (r.status()>=500) errors.push(r.url())})
    await page.goto(url+'/login')
    await page.getByPlaceholder('用户名').fill('amount_admin')
    await page.getByPlaceholder('密码').fill('LocalAudit123!')
    await page.getByRole('button',{name:/登\s*录/}).click()
    await page.waitForURL(u=>u.pathname!='/login')
    await page.goto(url+'/match?job_id='+ids.main_job)
    for (const label of ['已匹配','已人工确认','已排除']) {
      await page.getByRole('tab',{name:new RegExp('^'+label)}).click()
      await page.getByText('勾选仅统计销量',{exact:true}).waitFor()
      await page.getByRole('checkbox',{name:'全选当前页（20）'}).check()
      await page.getByRole('button',{name:'选择全部搜索结果的 26 条'}).click()
      await page.getByText('已选销量（26条）',{exact:true}).locator('..').getByText('2,275',{exact:true}).waitFor()
      await page.getByText('清空勾选',{exact:true}).click()
      await page.getByText('筛选总销量',{exact:true}).waitFor()
      console.log(label,'26 / 2275 OK')
    }
    await page.goto(url+'/manual')
    await page.getByRole('textbox',{name:'搜索使用手册'}).fill('已排除如何批量选择')
    await page.getByText(/取消本页全选会保留其他页的手动勾选/).waitFor()
    await page.screenshot({path:path.join(dir,'manual.png'),fullPage:true})
    const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()])
    const file=path.join(dir,'downloaded-manual.md')
    await download.saveAs(file)
    assert.deepEqual(fs.readFileSync(file),fs.readFileSync('docs/使用手册.md'))
    assert.deepEqual(errors,[])
    console.log('Downloaded manual matches current docs; no page errors or HTTP 5xx')
  } finally {
    await ctx.tracing.stop({path:path.join(dir,'manual.zip')})
    await browser.close()
  }
}
run().catch(e=>{console.error(e);process.exitCode=1})
