const { chromium } = require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_OUTPUT_DIR||path.join(root,'outputs/interference-ui-release-20261213/isolated');
const env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))),base=env.url,ids=env.ids;
const report={checks:[],pageErrors:[],serverErrors:[],expectedServerErrors:[],findings:[]};let browser,ctx,page;
async function api(url,method='GET',body,p=page){return p.evaluate(async({url,method,body})=>{const r=await fetch(url,{method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});return{status:r.status,body:await r.json()};},{url,method,body})}
async function check(name,fn){console.log('START',name);if(process.env.QA_CASES&&!process.env.QA_CASES.split(',').some(x=>name.startsWith(x)))return;try{report.checks.push({name,status:'passed',evidence:await fn()});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.stack});throw e}finally{fs.writeFileSync(path.join(out,process.env.QA_REPORT_FILE||'browser-results.json'),JSON.stringify(report,null,2))}}
async function login(username='series_admin'){const c=await browser.newContext({viewport:{width:1910,height:1000},acceptDownloads:true});const p=await c.newPage();p.setDefaultTimeout(30000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push(r.url())});await p.goto(base+'/login');await p.getByPlaceholder('用户名').fill(username);await p.getByPlaceholder('密码').fill('LocalAudit123!');await p.getByRole('button',{name:/登\s*录/}).click();await p.waitForURL(u=>u.pathname!='/login');return{c,p}}
async function shot(name,p=page){await p.screenshot({path:path.join(out,name+'.png'),fullPage:true})}
async function choose(control,label,p=page){await control.locator('.ant-select-selector').click();await p.locator('.ant-select-dropdown:visible').getByText(label,{exact:true}).click()}
const detail=(p=page)=>p.locator('.ant-card').filter({has:p.getByText('干扰项详情',{exact:true})}).last();
const archiveURL='/api/rules/filtered-items?clean_job_id='+ids.main_job;
async function archive(p=page){await p.goto(base+'/match?job_id='+ids.main_job);await p.getByRole('tab',{name:/^干扰项过滤/}).click();await p.locator('.ant-list-item').first().waitFor()}
async function selectRow(i,p=page){await p.locator('.ant-list-item').filter({hasText:ids.filtered[i].title}).click();await detail(p).getByText(ids.filtered[i].title,{exact:true}).waitFor()}
const sortLabels=[['default','默认排序'],['item_name_asc','商品名称 A→Z'],['item_name_desc','商品名称 Z→A'],['sales_qty_desc','销量从高到低'],['sales_qty_asc','销量从低到高'],['price_desc','价格从高到低'],['price_asc','价格从低到高'],['updated_at_desc','过滤时间从近到远'],['updated_at_asc','过滤时间从远到近']];
async function sort(label,p=page){const control=p.locator('.ant-select').filter({hasText:/(默认排序|商品名称 [AZ]→[AZ]|销量从高到低|销量从低到高|价格从高到低|价格从低到高|过滤时间从近到远|过滤时间从远到近)/}).first();const key=sortLabels.find(x=>x[1]===label)[0];const wait=p.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('sort_by')===key&&new URL(r.url()).searchParams.get('page')==='1'&&r.status()===200);wait.catch(()=>{});await choose(control,label,p);const body=await(await wait).json();await p.locator('.ant-list-item').filter({hasText:body.items[0].item_name}).waitFor();return body}
async function search(value,placeholder='搜索宝贝名称',p=page){const field=placeholder==='搜索原品牌'?'brand_raw':'item_name';const wait=p.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('keyword')===(value||null)&&new URL(r.url()).searchParams.get('search_by')===field&&r.status()===200);wait.catch(()=>{});await p.getByPlaceholder(placeholder).fill(value);await p.getByPlaceholder(placeholder).press('Enter');return(await wait).json()}
(async()=>{console.log('Launching isolated browser');browser=await chromium.launch({executablePath:process.env.QA_CHROME||'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,timeout:30000,args:['--disable-http2','--disable-quic']});({c:ctx,p:page}=await login());await ctx.tracing.start({screenshots:true,snapshots:true});
await check('B01 九种真实排序、全局分页与稳定同值',async()=>{
 await archive();const results=[];
 // Default is initially selected; changing away and back exercises all nine controls.
 for(const [key,label] of [...sortLabels.slice(1),sortLabels[0]]){
  const b=await sort(label);assert.equal(b.total,25);
  const expected=Array.from({length:25},(_,i)=>i).sort((a,b)=>{
   if(key==='default')return b-a;
   const field=key.replace(/_(asc|desc)$/,''),sign=key.endsWith('_asc')?1:-1;
   const value=i=>field==='item_name'?`Archive-${String(i).padStart(2,'0')}`:field==='sales_qty'?(i===24?null:i===23?0:(i%4+1)*1000):field==='price'?(i===24?null:100+i):i;
   const av=value(a),bv=value(b);if(av===null)return bv===null?b-a:1;if(bv===null)return -1;return (av<bv?-1:av>bv?1:0)*sign||b-a;
  }).map(i=>ids.filtered[i].id);
  assert.deepEqual(b.items.map(x=>x.id),expected.slice(0,20));
  const p2=await api(archiveURL+'&page=2&sort_by='+key);assert.deepEqual(p2.body.items.map(x=>x.id),expected.slice(20));results.push(key);
 }
 await page.locator('.ant-list-pagination').getByTitle('2',{exact:true}).click();await page.locator('.ant-list-item').filter({hasText:'Archive-04'}).waitFor();
 assert.equal((await sort('销量从低到高')).page,1);await page.locator('.ant-list-pagination .ant-pagination-item-active').filter({hasText:'1'}).waitFor();
 await shot('01-sorted-queue');return{sorts:results,total:25,pagination:true,zeroAndNull:true};
});
await check('B02 搜索与排序组合、空结果、字段切换',async()=>{
 let b=await search('Archive-0');assert.equal(b.total,10);assert.equal(b.items[0].sales_qty,1000);
 b=await search('no-such-product');assert.equal(b.total,0);await detail().getByText('请选择左侧干扰项记录',{exact:true}).waitFor();
 await search('');await choose(page.locator('.ant-select').filter({has:page.locator('.ant-select-selection-item[title="商品名称"]')}).first(),'原品牌');
 b=await search('Brand-A','搜索原品牌');assert.equal(b.total,13);assert.ok(b.items.every(x=>x.brand_raw==='Brand-A'));
 await choose(page.locator('.ant-select').filter({has:page.locator('.ant-select-selection-item[title="原品牌"]')}).first(),'商品名称');assert.equal(await page.getByPlaceholder('搜索宝贝名称').inputValue(),'');
 await page.locator('.ant-list-item').filter({hasText:'Archive-23'}).waitFor();return{productSearch:10,brandSearch:13,noResults:true,fieldReset:true};
});
await check('B03 销量格式、长文本折叠/展开/收起、字段独立与切条重置',async()=>{
 await archive();await selectRow(22);const card=detail();
 assert.match(await page.locator('.ant-list-item').filter({hasText:'Archive-22'}).innerText(),/销量 3,000/);
 await card.getByText('展开',{exact:true}).nth(1).waitFor();assert.equal(await card.getByText('展开',{exact:true}).count(),2);
 const keyword=card.locator('.ant-descriptions-item-content').filter({hasText:'长关键词'});
 const reason=card.locator('.ant-descriptions-item-content').filter({hasText:'https://example.com/'});
 const lines=await reason.locator('.ant-typography').evaluate(el=>({height:el.getBoundingClientRect().height,lineHeight:parseFloat(getComputedStyle(el).lineHeight)}));assert.ok(lines.height<=lines.lineHeight*2+1,JSON.stringify(lines));const before=await reason.boundingBox();await reason.getByText('展开',{exact:true}).click();assert.ok((await reason.boundingBox()).height>before.height);assert.equal(await reason.locator('.ant-typography').textContent(),'https://example.com/'+'reason-'.repeat(160)+'收起');
 assert.equal(await keyword.getByText('展开',{exact:true}).count(),1);
 await keyword.getByText('展开',{exact:true}).click();assert.match(await keyword.innerText(),/收起/);await shot('02-expanded');
 await reason.getByText('收起',{exact:true}).click();await reason.getByText('展开',{exact:true}).waitFor();await page.waitForFunction(el=>el.getBoundingClientRect().height<=parseFloat(getComputedStyle(el).lineHeight)*2+1,await reason.locator('.ant-typography').elementHandle());
 await selectRow(23);assert.match(await page.locator('.ant-list-item').filter({hasText:'Archive-23'}).innerText(),/销量 0/);assert.equal(await card.getByText('展开',{exact:true}).count(),0);assert.equal(await card.getByRole('link',{name:/打开商品/}).count(),0);
 await selectRow(24);assert.match(await page.locator('.ant-list-item').filter({hasText:'Archive-24'}).innerText(),/销量 -/);assert.equal(await card.getByText('展开',{exact:true}).count(),0);
 await selectRow(22);await card.getByText('展开',{exact:true}).nth(1).waitFor();assert.equal(await card.getByText('展开',{exact:true}).count(),2);
 const recover=card.getByRole('button',{name:'恢复/放行',exact:true});assert.equal(await recover.evaluate(el=>!!el.closest('.ant-card-head')),true);assert.equal(await page.getByRole('button',{name:'恢复/放行',exact:true}).count(),1);
 assert.match(await card.getByRole('link',{name:/打开商品/}).getAttribute('href'),/^https:\/\/item.jd.com\//);
 await shot('03-collapsed-header');
 await page.setViewportSize({width:1024,height:1000});await reason.getByText('展开',{exact:true}).waitFor();await shot('04-layout-1024');const widths=await page.evaluate(()=>({document:document.documentElement.scrollWidth,viewport:innerWidth}));await page.setViewportSize({width:1910,height:1000});
 return{twoFields:true,reversible:true,selectionReset:true,headerActions:true,shortAndEmpty:true,widths};
});
await check('B04 右上角恢复取消/确认、重复/不存在异常、队列和数据状态',async()=>{
 await selectRow(22);const id=ids.filtered[22].id;
 await detail().getByRole('button',{name:'恢复/放行',exact:true}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:/取\s*消/}).click();assert.ok((await api(archiveURL)).body.items.some(x=>x.id===id));
 await detail().getByRole('button',{name:'恢复/放行',exact:true}).click();const wait=page.waitForResponse(r=>r.url().endsWith('/filtered-items/'+id+'/recover')&&r.request().method()==='POST');await page.locator('.ant-popover:visible').getByRole('button',{name:'恢复/放行',exact:true}).click();assert.equal((await wait).status(),200);
 await page.locator('.ant-list-item').filter({hasText:'Archive-22'}).waitFor({state:'hidden'});assert.equal((await api(archiveURL)).body.total,24);
 assert.equal((await api('/api/rules/filtered-items/'+id+'/recover','POST')).status,404);assert.equal((await api('/api/rules/filtered-items/999999/recover','POST')).status,404);
 assert.equal((await api(archiveURL+'&page=0')).status,422);await shot('05-after-recovery');return{recovered:id,cancelUnchanged:true,total:24,repeat:404,missing:404,badPage:422};
});
await check('B05 共享干扰项存档默认排序、搜索和批量恢复',async()=>{
 await page.goto(base+'/rules?tab=filtered&job_id='+ids.main_job);await page.getByRole('tab',{name:'干扰项存档',exact:true}).click();await page.getByRole('cell',{name:'Archive-24',exact:true}).waitFor();
 const rows=page.locator('.ant-table-tbody tr');assert.match(await rows.first().innerText(),/Archive-24/);
 const input=page.getByPlaceholder('搜索命中规则');await input.fill('Archive-21');await input.press('Enter');await page.getByRole('cell',{name:'Archive-21',exact:true}).waitFor();await rows.first().getByRole('checkbox').check();
 let wait=page.waitForResponse(r=>r.url().includes('/filtered-items/recover-batch')&&r.request().method()==='POST');await page.getByRole('button',{name:/批量恢复（1）/}).click();assert.equal((await wait).status(),200);
 await page.getByRole('cell',{name:'Archive-21',exact:true}).waitFor({state:'hidden'});assert.equal((await api(archiveURL)).body.total,23);await shot('06-archive-regression');return{legacyDefault:true,search:true,batchRecovered:ids.filtered[21].id,total:23};
});
await check('B06 关联复核队列排序、排除撤销、忽略恢复',async()=>{
 await page.goto(base+'/match?job_id='+ids.main_job);await page.getByRole('tab',{name:/^已匹配/}).click();await page.getByText(ids.rows.main6.title,{exact:true}).first().click();await page.getByText('当前型号',{exact:true}).waitFor();
 const card=()=>page.locator('.ant-card').filter({has:page.getByText('详情处理',{exact:true})}).last();
 const id=ids.rows.main6.id;await card().getByRole('button',{name:/排除$/}).click();await page.getByRole('tab',{name:/^已排除/}).click();await page.getByText(ids.rows.main6.title,{exact:true}).first().click();await card().getByRole('button',{name:/撤销$/}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:/撤\s*销/}).click();
 await page.getByRole('tab',{name:/^已匹配/}).click();await page.getByText(ids.rows.main6.title,{exact:true}).first().click();await card().getByRole('button',{name:/忽略$/}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:/忽\s*略/}).click();
 await page.getByRole('tab',{name:/^已忽略/}).click();await page.getByText(ids.rows.main6.title,{exact:true}).first().click();await card().getByRole('button',{name:/恢复处理$/}).click();await page.locator('.ant-popover:visible').getByRole('button',{name:'恢复处理',exact:true}).click();
 assert.equal((await api('/api/match/items/'+id+'/review-detail')).body.match_status,'matched');
 await page.getByRole('tab',{name:/^待确认/}).click();const wait=page.waitForResponse(r=>r.url().includes('/pending?')&&r.url().includes('sort_by=sales_qty_desc'));await choose(page.locator('.ant-select').filter({has:page.locator('.ant-select-selection-item[title="默认排序"]')}).first(),'销量从高到低');const numeric=await wait;let numericSort='passed';if(numeric.status()===500){assert.match(JSON.stringify(await numeric.json()),/isnull/);numericSort='blocked-SQLite-MySQL-ISNULL';report.expectedServerErrors.push(numeric.url());report.findings.push({severity:'environment-difference',endpoint:'GET /api/match/{job}/pending?sort_by=sales_qty_desc',observed:'原有普通队列使用MySQL ISNULL()，SQLite不支持，返回500；本次干扰项排序已使用兼容SQL并通过九种排序。'});}else assert.equal(numeric.status(),200);
 const nameWait=page.waitForResponse(r=>r.url().includes('/pending?')&&r.url().includes('sort_by=item_name_asc'));await choose(page.locator('.ant-select').filter({has:page.locator('.ant-select-selection-item[title="销量从高到低"]')}).first(),'商品名称 A→Z');assert.equal((await nameWait).status(),200);await shot('07-review-regression');return{excludeRevert:true,ignoreRestore:true,nameSort:true,numericSort};
});
await check('B07 管理员、受限账号、匿名和无模块权限边界',async()=>{
 const {c,p}=await login('series_limited');try{await archive(p);assert.equal((await api(archiveURL+'&sort_by=sales_qty_desc','GET',undefined,p)).body.total,23);assert.equal((await api('/api/match/'+ids.hidden_job+'/pending','GET',undefined,p)).status,404);
 const hidden=await api('/api/rules/filtered-items?clean_job_id='+ids.hidden_job,'GET',undefined,p);assert.equal(hidden.status,200);assert.equal(hidden.body.total,0);
 await shot('08-limited',p)}finally{await c.close()}
 const denied=await login('series_denied');try{assert.equal((await api('/api/match/'+ids.main_job+'/pending','GET',undefined,denied.p)).status,403);await denied.p.goto(base+'/match?job_id='+ids.main_job);await denied.p.getByText('无权限访问',{exact:true}).waitFor();const r=await api(archiveURL,'GET',undefined,denied.p);assert.equal(r.status,403)}finally{await denied.c.close()}
 assert.equal((await page.request.get(base+archiveURL)).status(),401);return{limitedOwn:true,matchHidden:404,matchDenied:403,anonymous:401,knownFindings:report.findings.length};
});
await check('B08 手册站内显示/搜索与真实下载一致',async()=>{
 await page.goto(base+'/manual');await page.getByRole('textbox',{name:'搜索使用手册'}).fill('干扰项过滤：排序、销量与恢复');await page.getByText('干扰项过滤：排序、销量与恢复',{exact:true}).waitFor();await shot('09-manual');
 const [download]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()]);await download.saveAs(path.join(out,'downloaded-manual.md'));assert.equal(fs.readFileSync(path.join(out,'downloaded-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,report.expectedServerErrors);return{downloadExact:true,pageErrors:0,unexpectedServerErrors:0,expectedEnvironmentErrors:report.expectedServerErrors.length};
});

await check('B09 真实响应乱序与跨任务隔离',async()=>{
 await archive();
 async function holdDescending(){
  let markFetched,release,armed=true;
  const fetched=new Promise(r=>markFetched=r),gate=new Promise(r=>release=r);
  const handler=async route=>{const url=new URL(route.request().url());if(armed&&url.searchParams.get('clean_job_id')===String(ids.main_job)&&url.searchParams.get('sort_by')==='sales_qty_desc'){armed=false;const response=await route.fetch();markFetched();await gate;await route.fulfill({response});}else await route.continue()};
  await page.route('**/api/rules/filtered-items?**',handler);
  return {fetched,release,handler};
 }
 const sortControl=()=>page.locator('.ant-select').filter({hasText:/(默认排序|销量从高到低|销量从低到高)/}).first();
 let hold=await holdDescending();await choose(sortControl(),'销量从高到低');await hold.fetched;
 let next=page.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('sort_by')==='sales_qty_asc');await choose(sortControl(),'销量从低到高');await next;
 let late=page.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('sort_by')==='sales_qty_desc');hold.release();await late;
 await page.locator('.ant-list-item').first().filter({hasText:'Archive-23'}).waitFor();assert.match(await detail().innerText(),/Archive-23/);await page.unroute('**/api/rules/filtered-items?**',hold.handler);
 hold=await holdDescending();await choose(sortControl(),'销量从高到低');await hold.fetched;
 next=page.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('clean_job_id')===String(ids.hidden_job));
 const job=page.locator('.ant-select').filter({hasText:/系列展示验收-main/}).first();await job.locator('.ant-select-selector').click();await page.locator('.ant-select-dropdown:visible').getByText(/系列展示验收-hidden/).click();await next;
 late=page.waitForResponse(r=>r.url().includes('/rules/filtered-items?')&&new URL(r.url()).searchParams.get('clean_job_id')===String(ids.main_job)&&new URL(r.url()).searchParams.get('sort_by')==='sales_qty_desc');hold.release();await late;
 await page.locator('.ant-list-item').first().filter({hasText:'PRIVATE-ARCHIVE'}).waitFor();await detail().getByText('PRIVATE-ARCHIVE',{exact:true}).waitFor();assert.equal(await page.locator('.ant-list-item').filter({hasText:'Archive-'}).count(),0);await page.unroute('**/api/rules/filtered-items?**',hold.handler);await shot('10-stale-cross-task');return{realBackendResponses:true,outOfOrderSortIgnored:true,latePreviousTaskIgnored:true,network:'only delayed real responses, no replacement payload'};
});

})().catch(async e=>{report.failure=e.stack;console.error(e);if(page){await shot('failure').catch(()=>{});fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText().catch(()=>''))}process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,process.env.QA_REPORT_FILE||'browser-results.json'),JSON.stringify(report,null,2));if(ctx)await ctx.tracing.stop({path:path.join(out,process.env.QA_TRACE_FILE||'trace.zip')}).catch(()=>{});if(browser)await browser.close()});
