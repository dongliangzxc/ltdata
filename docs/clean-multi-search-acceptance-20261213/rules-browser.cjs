// The legacy Rules archive also consumes listFilteredItems; exercise its real UI.
const {chromium}=require(process.env.QA_PLAYWRIGHT||'/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const out=process.env.QA_OUTPUT_DIR||path.resolve(__dirname,'../../outputs/clean-multi-search-20261213');
const env=JSON.parse(fs.readFileSync(path.join(out,'environment.json')));let browser,context;
const report={checks:[],errors:[]};
(async()=>{
 browser=await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});
 context=await browser.newContext({viewport:{width:1680,height:1000}});await context.tracing.start({screenshots:true,snapshots:true});
 const page=await context.newPage();page.on('pageerror',e=>report.errors.push(e.message));
 await page.goto(env.url+'/login');await page.getByPlaceholder('用户名').fill('series_admin');await page.getByPlaceholder('密码').fill('LocalAudit123!');await page.getByRole('button',{name:/登\s*录/}).click();await page.waitForURL(u=>u.pathname!='/login');
 await page.goto(env.url+'/rules?tab=filtered&job_id='+env.ids.main_job);await page.getByRole('tab',{name:'干扰项存档',exact:true}).click();
 const input=page.getByPlaceholder('搜索命中规则');
 for(const [keyword,total]of [['干扰过滤测试商品 不存在',1],['不存在1，不存在2',0],['',1]]){
  const response=page.waitForResponse(r=>r.url().includes('/api/rules/filtered-items?')&&new URL(r.url()).searchParams.get('keyword')===(keyword||null));
  await input.fill(keyword);await input.press('Enter');const r=await response;assert.equal(r.status(),200);assert.equal((await r.json()).total,total);
  if(total)await page.getByRole('cell',{name:'干扰过滤测试商品',exact:true}).waitFor();else {await page.locator('.ant-table-placeholder').waitFor();assert.equal(await page.locator('.ant-table-tbody tr[data-row-key]').count(),0)};
  report.checks.push({keyword,total,status:'passed'});
 }
 await page.screenshot({path:path.join(out,'rules-archive.png'),fullPage:true});assert.deepEqual(report.errors,[]);
})().catch(e=>{report.failure=e.stack;process.exitCode=1;console.error(e)}).finally(async()=>{fs.writeFileSync(path.join(out,'rules-browser-results.json'),JSON.stringify(report,null,2));if(context){await context.tracing.stop({path:path.join(out,'trace-rules.zip')});await context.close()}if(browser)await browser.close()});
