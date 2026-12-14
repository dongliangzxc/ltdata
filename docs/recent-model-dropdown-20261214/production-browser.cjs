// Read-only production checks. No tokens, HAR or production traces are persisted.
const {chromium}=require(process.env.QA_PLAYWRIGHT||'/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_RELEASE_DIR,base='https://data.runtotech.com';
const before=JSON.parse(fs.readFileSync(path.join(out,'data-before-prepare.json')));
const report={checks:[],pageErrors:[],serverErrors:[],blockedWrites:[]};let browser,page,job,rows,ids;const contexts=[];
function account(admin){const script=`import json
from datetime import datetime,timedelta
from jose import jwt
from app.models.database import SessionLocal
from app.models.schemas import User
from app.core.config import settings
with SessionLocal() as db:
 users=db.query(User).filter(User.is_active==1).order_by(User.id).all()
 choices=[u for u in users if ${admin?'u.is_admin':"not u.is_admin and 'processing_workbench' in (u.permissions or []) and u.category_permissions"}]
 if not choices: print('null')
 else:
  u=choices[0]
  print(json.dumps({'token':jwt.encode({'sub':u.username,'exp':datetime.utcnow()+timedelta(minutes=30)},settings.SECRET_KEY,algorithm='HS256'),'categories':u.category_permissions or []}))
`;return JSON.parse(cp.execFileSync('ssh',['-o','BatchMode=yes','root@39.107.251.184','docker exec -i ltdata-backend-1 python -'],{input:script,encoding:'utf8'}))}
async function session(admin){const info=account(admin);assert.ok(info,'An existing permitted account is required');const c=await browser.newContext({viewport:{width:1680,height:1100},acceptDownloads:true});contexts.push(c);await c.addInitScript(t=>localStorage.setItem('token',t),info.token);await c.route('**/api/**',route=>{if(!['GET','HEAD','OPTIONS'].includes(route.request().method())){report.blockedWrites.push({method:route.request().method(),path:new URL(route.request().url()).pathname});return route.abort()}return route.continue()});const p=await c.newPage();p.setDefaultTimeout(30000);p.setDefaultNavigationTimeout(45000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push({path:new URL(r.url()).pathname,status:r.status()})});return{p,info}}
async function api(url,p=page){return p.evaluate(async url=>{const r=await fetch(url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return{status:r.status,body:await r.json()};},url)}
async function check(name,fn){console.log('START',name);try{const evidence=await fn();report.checks.push({name,status:'passed',evidence});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.stack});throw e}finally{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(report,null,2))}}
// The only attempted confirmation is aborted in the browser. Never synthesize a successful save.
const card=()=>page.locator('.ant-card').filter({has:page.getByText('详情处理',{exact:true})}).last();
const select=()=>card().locator('.ant-select').filter({has:page.getByRole('combobox')}).first();
const dropdown=()=>page.locator('.ant-select-dropdown:visible');
async function shot(name){await page.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
async function choose(row){await page.locator('[data-review-id="'+row.id+'"]').click();await card().getByText(row.item_name,{exact:true}).waitFor()}
async function openModels(){await select().locator('.ant-select-selector').click();await dropdown().locator('.ant-select-item-option-content').first().waitFor();}
let original,probePath;
(async()=>{
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-http2','--disable-quic']});page=(await session(true)).p;await page.goto(base+'/manual',{waitUntil:'domcontentloaded'});
 await check('P01 真实任务原品牌检索、空白型号输入框和候选入口',async()=>{
  for(const candidate of before.sample_jobs){const r=await api('/api/match/'+candidate.id+'/pending?status=pending&page_size=20');if(r.status===200&&r.body.items.length>=3&&r.body.items.some(row=>row.brand_raw)){job=candidate;rows=r.body.items;break}}
  assert.ok(job);const brand=String(rows.find(row=>row.brand_raw).brand_raw);await page.goto(base+'/match?job_id='+job.id,{waitUntil:'domcontentloaded'});await page.getByRole('tab',{name:/^待确认/}).click();const field=page.locator('.ant-select').filter({has:page.locator('.ant-select-selection-item').getByText('商品名称',{exact:true})});await field.click();await dropdown().getByText('原品牌',{exact:true}).click();await page.getByPlaceholder('搜索原品牌').fill(brand);const response=page.waitForResponse(r=>r.url().includes('/pending?')&&new URL(r.url()).searchParams.get('search_by')==='brand_raw'&&new URL(r.url()).searchParams.get('keyword')===brand);await page.getByPlaceholder('搜索原品牌').press('Enter');const r=await response;assert.equal(r.status(),200);rows=(await r.json()).items;assert.ok(rows.length);await choose(rows[0]);await openModels();assert.equal(await select().getByRole('combobox').inputValue(),'');await shot('production-01-brand-model-search');await page.keyboard.press('Escape');return{job:job.id,brandSearch:true,firstSearchEmpty:true};
 });
 await check('P02 单次选型请求探针被拦截，失败不写入且不记忆',async()=>{
  const id=rows[0].id;original=(await api('/api/match/items/'+id+'/review-detail')).body;await openModels();const first=dropdown().locator('.ant-select-item-option-content').first();const label=await first.innerText();await select().getByRole('combobox').fill(label);const request=page.waitForRequest(r=>r.method()==='PUT'&&new URL(r.url()).pathname==='/api/match/confirm/'+id);await dropdown().getByText(label,{exact:true}).first().click();probePath=new URL((await request).url()).pathname;await select().locator('input').waitFor({state:'attached'});await page.waitForFunction(()=>!document.querySelector('.ant-select-disabled input[role=combobox]'));
  const after=(await api('/api/match/items/'+id+'/review-detail')).body;assert.equal(after.model_id,original.model_id);assert.equal(after.match_status,original.match_status);assert.equal(await card().getByRole('button',{name:'确认完成',exact:true}).count(),0);await openModels();assert.equal(await select().getByRole('combobox').inputValue(),'');await select().getByRole('combobox').fill('RECENT-MODEL-NONEXISTENT-QA');await dropdown().locator('.ant-select-item-empty').waitFor();await select().getByRole('combobox').fill('');await dropdown().locator('.ant-select-item-option-content').first().waitFor();await shot('production-02-search-and-failure');await page.keyboard.press('Escape');return{abortedConfirmation:probePath,sameModelAndStatus:true,noSuccessMemory:true,clearSearchRestoresOptions:true,productionSaveSucceeded:false};
 });
 await check('P03 连续下一条及已上线争议、新建、型号视图入口保留',async()=>{
  if(rows.length>1){await choose(rows[0]);await card().getByRole('button',{name:'继续下一条',exact:true}).click();await card().getByText(rows[1].item_name,{exact:true}).waitFor();await openModels();assert.equal(await select().getByRole('combobox').inputValue(),'');await page.keyboard.press('Escape')}
  await card().getByRole('button',{name:'暂存争议',exact:true}).waitFor();await card().getByRole('button',{name:/新建型号$/}).waitFor();await page.getByText('显示币种',{exact:true}).waitFor();assert.equal(await page.getByRole('button',{name:'导出',exact:true}).first().isDisabled(),true,'未完成任务的导出校验保持');await page.getByText('型号核对与属性',{exact:true}).click();assert.equal(await page.getByRole('switch',{name:'属性完整时直接人工确认'}).isChecked(),false);await page.getByText('商品复核',{exact:true}).click();await shot('production-03-retained-navigation');return{nextRow:rows.length>1,disputeAndCreateRetained:true,modelViewDefault:false};
 });
 await check('P04 手册显示搜索、真实下载与已提交文档一致',async()=>{
  await page.goto(base+'/manual',{waitUntil:'domcontentloaded'});await page.getByRole('textbox',{name:'搜索使用手册'}).fill('连续补同品牌同型号商品');await page.getByText(/点击该选项才会保存到本条商品/).waitFor();await shot('production-04-manual');const[d]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()]);await d.saveAs(path.join(out,'production-manual.md'));const text=fs.readFileSync(path.join(out,'production-manual.md'),'utf8');assert.equal(text,fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));for(const phrase of ['商品ID与多个条件搜索','干扰项过滤：排序、销量与恢复','暂存争议','月度汇率','USD实际价格','输入框保持空白','仅下方候选列表推荐','整个任务'])assert.ok(text.includes(phrase),phrase);return{downloadExact:true,existingChaptersPreserved:true};
 });
 await check('P05 既有受限账号品类隔离与匿名401',async()=>{
  const limited=await session(false);await limited.p.goto(base+'/manual',{waitUntil:'domcontentloaded'});const hidden=[...before.archive_jobs,...before.sample_jobs].find(j=>j.category_code&&!limited.info.categories.includes(j.category_code));assert.ok(hidden);assert.equal((await api('/api/match/'+hidden.id+'/summary',limited.p)).status,404);assert.equal((await page.request.get(base+'/api/match/'+job.id+'/summary')).status(),401);return{hiddenTask404:true,anonymous401:true};
 });
 await check('P06 业务写入及页面异常审计',async()=>{
  assert.deepEqual(report.blockedWrites,[{method:'PUT',path:probePath}]);assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{abortedProbe:1,actualBusinessWrites:0,pageErrors:0,server500:0,successfulSaveAndMemoryVerifiedInIsolation:true};
 });
})().catch(async e=>{report.failure=e.stack;console.error(e);if(page)await shot('production-failure').catch(()=>{});process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(report,null,2));for(const c of contexts)await c.close();if(browser)await browser.close()});
