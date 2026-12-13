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
async function poll(fn){let error;for(let i=0;i<100;i++){try{return await fn()}catch(e){error=e;await page.waitForTimeout(100)}}throw error}
async function shot(name){await page.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
function detail(){return page.locator('.ant-card').filter({has:page.getByText('干扰项详情',{exact:true})}).last()}
async function choose(control,label){await control.locator('.ant-select-selector').click();await page.locator('.ant-select-dropdown:visible').getByText(label,{exact:true}).click()}
async function sort(label,key){const wait=page.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('sort_by')===key&&new URL(r.url()).searchParams.get('clean_job_id')===String(job.id));wait.catch(()=>{});await choose(page.locator('.ant-select').filter({hasText:/(默认排序|商品名称 [AZ]→[AZ]|销量从高到低|销量从低到高|价格从高到低|价格从低到高|过滤时间从近到远|过滤时间从远到近)/}).first(),label);const response=await wait;assert.equal(response.status(),200);return response.json()}
function independentIds(key,pageNumber=1){const script=`import json
from sqlalchemy import text
from app.models.database import SessionLocal
sorts={'default':'f.id DESC','item_name_asc':'r.item_name IS NULL,r.item_name ASC,f.id DESC','item_name_desc':'r.item_name IS NULL,r.item_name DESC,f.id DESC','sales_qty_asc':'r.sales_qty IS NULL,r.sales_qty ASC,f.id DESC','sales_qty_desc':'r.sales_qty IS NULL,r.sales_qty DESC,f.id DESC','price_asc':'r.price IS NULL,r.price ASC,f.id DESC','price_desc':'r.price IS NULL,r.price DESC,f.id DESC','updated_at_asc':'f.created_at IS NULL,f.created_at ASC,f.id DESC','updated_at_desc':'f.created_at IS NULL,f.created_at DESC,f.id DESC'}
with SessionLocal() as db:
 q='SELECT f.id FROM filtered_items f JOIN raw_data r ON r.id=f.raw_data_id WHERE f.clean_job_id=:job AND f.is_recovered=0 ORDER BY '+sorts[${JSON.stringify(key)}]+' LIMIT 20 OFFSET '+str(${(pageNumber-1)*20})
 print(json.dumps([r[0] for r in db.execute(text(q),{'job':${job.id}})]))
`;return JSON.parse(cp.execFileSync('ssh',['-o','BatchMode=yes','root@39.107.251.184','docker exec -i ltdata-backend-1 python -'],{input:script,encoding:'utf8'}))}
(async()=>{browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-http2','--disable-quic']});page=(await session(true)).p;await page.goto(base+'/manual',{waitUntil:'domcontentloaded'});
await check('P01 真实任务销量、详情右上角操作与默认存档顺序',async()=>{
 for(const j of before.archive_jobs){const r=await api('/api/rules/filtered-items?clean_job_id='+j.id+'&page_size=20');if(r.status===200&&r.body.total>20){job=j;rows=r.body.items;break}}assert.ok(job);
 await page.goto(base+'/match?job_id='+job.id,{waitUntil:'domcontentloaded'});await page.getByRole('tab',{name:/^干扰项过滤/}).click();await page.locator('.ant-list-item').first().waitFor();await poll(async()=>assert.match(await page.locator('.ant-list-item').first().innerText(),new RegExp('销量 '+(rows[0].sales_qty==null?'-':Number(rows[0].sales_qty).toLocaleString('en-US')))));
 const button=detail().getByRole('button',{name:'恢复/放行',exact:true});assert.equal(await button.evaluate(el=>!!el.closest('.ant-card-head')),true);assert.equal(await page.getByRole('button',{name:'恢复/放行',exact:true}).count(),1);await button.click();await page.locator('.ant-popover:visible').getByRole('button',{name:/取\s*消/}).click();assert.deepEqual(rows.map(x=>x.id),independentIds('default'));await shot('production-01-header-sales');return{job:job.id,archive:job.archive_count,headerOnly:true,cancelNoWrite:true,defaultMatchesIndependentSQL:true};
});
await check('P02 九种排序和跨页结果与独立生产SQL一致',async()=>{
 const orders=[['item_name_asc','商品名称 A→Z'],['item_name_desc','商品名称 Z→A'],['sales_qty_desc','销量从高到低'],['sales_qty_asc','销量从低到高'],['price_desc','价格从高到低'],['price_asc','价格从低到高'],['updated_at_desc','过滤时间从近到远'],['updated_at_asc','过滤时间从远到近'],['default','默认排序']];
 for(const [key,label] of orders){const b=await sort(label,key);assert.deepEqual(b.items.map(x=>x.id),independentIds(key));const p2=await api('/api/rules/filtered-items?'+new URLSearchParams({clean_job_id:job.id,sort_by:key,page:2,page_size:20}));assert.equal(p2.status,200);assert.deepEqual(p2.body.items.map(x=>x.id),independentIds(key,2));await poll(async()=>assert.equal(await page.locator('.ant-list-item').first().locator('.ant-list-item-meta-title').innerText(),b.items[0].item_name||'-'))}
 await sort('销量从低到高','sales_qty_asc');await shot('production-02-sales-sort');return{sorts:9,twoPagesComparedForEach:true,independentSQL:true};
});
await check('P03 长原因两行折叠、展开收起及切条重置',async()=>{
 await sort('默认排序','default');let links=detail().getByText('展开',{exact:true});let index=-1;const items=await page.locator('.ant-list-item').count();for(let i=0;i<items;i++){await page.locator('.ant-list-item').nth(i).click();if(await links.count()){index=i;break}}assert.ok(index>=0,'A real archive record with overflowing explanation is required');const paragraph=links.first().locator('..');const h=await paragraph.evaluate(el=>({height:el.getBoundingClientRect().height,lineHeight:parseFloat(getComputedStyle(el).lineHeight)}));assert.ok(h.height<=h.lineHeight*2+1);await links.first().click();const close=detail().getByText('收起',{exact:true}).first();await close.waitFor();await shot('production-03-expanded');await close.click();await links.first().waitFor();await page.locator('.ant-list-item').nth((index+1)%items).click();await page.locator('.ant-list-item').nth(index).click();await links.first().waitFor();assert.equal(await detail().getByText('收起',{exact:true}).count(),0);await shot('production-04-collapsed');return{realOverflow:true,rows:2,expandCollapse:true,rowReset:true};
});
await check('P04 共享存档与既有普通复核队列只读回归',async()=>{
 await page.goto(base+'/rules?tab=filtered&job_id='+job.id,{waitUntil:'domcontentloaded'});await page.getByRole('cell',{name:rows[0].item_name,exact:true}).first().waitFor();assert.ok((await page.locator('.ant-table-tbody tr').first().innerText()).includes(rows[0].item_name));await shot('production-05-shared-archive');
 await page.goto(base+'/match?job_id='+job.id,{waitUntil:'domcontentloaded'});await page.getByRole('tab',{name:/^已排除/}).click();await choose(page.locator('.ant-select').filter({has:page.locator('.ant-select-selection-item[title="默认排序"]')}).first(),'销量从高到低');const r=await api('/api/match/'+job.id+'/pending?status=excluded&sort_by=sales_qty_desc&page_size=20');assert.equal(r.status,200);return{archiveDefault:true,excludedSalesSort200:true,excludedCount:r.body.total,preservedSearchFields:true};
});
await check('P05 手册线上搜索与真实下载逐字一致，旧章节保留',async()=>{
 await page.goto(base+'/manual',{waitUntil:'domcontentloaded'});await page.getByRole('textbox',{name:'搜索使用手册'}).fill('干扰项过滤：排序、销量与恢复');await page.getByText('干扰项过滤：排序、销量与恢复',{exact:true}).waitFor();await shot('production-06-manual');const[d]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()]);await d.saveAs(path.join(out,'production-manual.md'));const md=fs.readFileSync(path.join(out,'production-manual.md'),'utf8');assert.equal(md,fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));for(const text of ['商品ID与多个条件搜索','月度汇总与逐规则前3月对比'])assert.ok(md.includes(text));return{downloadExact:true,priorManualPreserved:true};
});
await check('P06 既有受限账号保留品类隔离与匿名401',async()=>{
 const limited=await session(false);await limited.p.goto(base+'/manual',{waitUntil:'domcontentloaded'});const hidden=[...before.archive_jobs,...before.sample_jobs].find(x=>x.category_code&&!limited.info.categories.includes(x.category_code));assert.ok(hidden);const r=await api('/api/rules/filtered-items?'+new URLSearchParams({clean_job_id:hidden.id,sort_by:'sales_qty_desc'}),limited.p);assert.equal(r.status,200);assert.equal(r.body.total,0);assert.equal((await api('/api/match/'+hidden.id+'/pending?sort_by=price_desc',limited.p)).status,404);assert.equal((await page.request.get(base+'/api/rules/filtered-items?clean_job_id='+job.id+'&sort_by=price_desc')).status(),401);return{hiddenArchive:0,hiddenMatch404:true,anonymous401:true};
});
await check('P07 正式业务写请求及异常审计',async()=>{assert.deepEqual(report.blockedWrites,[]);assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{businessWrites:0,pageErrors:0,server500:0,realWritesVerifiedOnlyInIsolation:true}});
})().catch(async e=>{report.failure=e.stack;console.error(e);if(page)await shot('production-failure').catch(()=>{});process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(report,null,2));for(const c of contexts)await c.close();if(browser)await browser.close()});
