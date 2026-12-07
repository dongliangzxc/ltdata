const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict');
const out=__dirname,root=path.resolve(out,'../..'),env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))),ids=env.ids.ai_supplement;
const snap=()=>JSON.parse(cp.execFileSync(path.join(root,'backend/.venv/bin/python'),[path.join(out,'snapshot.py')],{encoding:'utf8'}));
const report={checks:[],errors:[],server500:[],expectedAbortedRequests:0};let browser,context,page;
function row(id){return snap().matches.find(r=>r.id===id)}
async function check(name,fn){try{report.checks.push({name,status:'passed',evidence:await fn()});console.log('PASS',name);}catch(e){report.checks.push({name,status:'failed',error:e.stack});await page.screenshot({path:path.join(out,'supplement-failure.png')});fs.writeFileSync(path.join(out,'supplement-failure-body.txt'),await page.locator('body').innerText());throw e;}finally{fs.writeFileSync(path.join(out,'browser-supplement-results.json'),JSON.stringify(report,null,2));}}
async function start(){await page.goto(env.url+'/match?job_id='+ids.job);await page.getByRole('button',{name:'勾选当前页',exact:true}).click();await page.getByRole('button',{name:/模型确认已选/}).click();const wait=page.waitForRequest(r=>r.url().includes('/api/match/ai/confirm/'));await page.getByRole('dialog').getByRole('button',{name:'开始模型确认',exact:true}).click();await wait;}
(async()=>{browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});context=await browser.newContext({viewport:{width:1550,height:1100}});await context.tracing.start({screenshots:true,snapshots:true});page=await context.newPage();page.setDefaultTimeout(20000);page.on('pageerror',e=>report.errors.push(e.message));page.on('response',r=>{if(r.status()===500)report.server500.push(r.url());});try{
 await page.goto(env.url+'/login');await page.getByPlaceholder('用户名').fill('audit_admin');await page.getByPlaceholder('密码').fill('LocalAudit123!');await page.getByRole('button',{name:'登 录'}).click();await page.waitForURL(u=>u.pathname!='/login');
 await check('11 停止后续请求：当前真实模型响应完成，其余不请求',async()=>{
  let requests=0,release;const hold=new Promise(r=>release=r);
  await page.route('**/api/match/ai/confirm/*',async route=>{requests++;const response=await route.fetch({timeout:90000});await hold;await route.fulfill({response});});
  await start();await page.getByRole('button',{name:'停止后续请求',exact:true}).click();release();await page.getByRole('dialog').getByText('1 / 3',{exact:true}).waitFor({timeout:90000});await page.getByRole('dialog').getByRole('button',{name:/关\s*闭/}).waitFor();
  assert.equal(requests,1);assert.equal(row(ids.rows[0]).match_status,'ai_confirmed');assert.equal(row(ids.rows[1]).match_status,'pending');assert.equal(row(ids.rows[2]).match_status,'pending');await page.screenshot({path:path.join(out,'11-stop.png')});await page.getByRole('dialog').getByRole('button',{name:/关\s*闭/}).click();await page.unroute('**/api/match/ai/confirm/*');return {requests,rows:ids.rows.map(row)};
 });
 await check('12 浏览器网络失败：原记录不改，显示错误且不重试',async()=>{
  const before=snap();let requests=0;await page.route('**/api/match/ai/confirm/*',async route=>{requests++;report.expectedAbortedRequests++;await route.abort('failed');});
  await start();await page.getByRole('dialog').getByText('2 / 2',{exact:true}).waitFor();assert.deepEqual(snap(),before);assert.equal(requests,2);assert.match(await page.getByRole('dialog').innerText(),/请求失败/);await page.getByRole('dialog').getByRole('button',{name:/关\s*闭/}).click();await page.unroute('**/api/match/ai/confirm/*');return {requests,upstreamCalls:0,noRetries:true};
 });
 await check('13 切换任务：旧批次结果不串到新任务，不再请求后续记录',async()=>{
  let requests=0,ready,release;const responseReady=new Promise(r=>ready=r),hold=new Promise(r=>release=r);
  await page.route('**/api/match/ai/confirm/*',async route=>{requests++;const response=await route.fetch({timeout:90000});ready();await hold;try{await route.fulfill({response});}catch{report.expectedAbortedRequests++;}});
  await start();await responseReady;await page.goto(env.url+'/match?job_id='+env.ids.ai_incomplete.job);await page.getByText('模型确认缺属性验收',{exact:false}).first().waitFor();release();await page.waitForLoadState('networkidle');assert.equal(requests,1);assert.equal(row(ids.rows[1]).match_status,'ai_confirmed');assert.equal(row(ids.rows[2]).match_status,'pending');assert.equal(await page.getByRole('dialog').count(),0);await page.unroute('**/api/match/ai/confirm/*');return {requests,oldResult:row(ids.rows[1]),remaining:row(ids.rows[2])};
 });
 await check('14 平台统计包含模型确认且显示合并口径，页面正常',async()=>{
  await page.goto(env.url+'/stats');await page.getByText('人工/模型确认',{exact:true}).first().waitFor();
  const result=await page.evaluate(async()=>{const r=await fetch('/api/stats/overview',{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return {status:r.status,body:await r.json()};});assert.equal(result.status,200);
  const confirmed=snap().matches.filter(r=>r.match_status==='confirmed'||r.match_status==='ai_confirmed').length;assert.equal(result.body.data.match.confirmed,confirmed);await page.screenshot({path:path.join(out,'14-stats.png')});return {confirmed,match:result.body.data.match};
 });
 await check('15 1024宽度新批量入口及结果弹窗可操作',async()=>{
  await page.setViewportSize({width:1024,height:1000});await page.goto(env.url+'/match?job_id='+ids.job);await page.getByText('模型复核候选',{exact:true}).waitFor();await page.getByRole('button',{name:'勾选当前页',exact:true}).click();await page.getByRole('button',{name:/模型确认已选/}).click();const bounds=await page.getByRole('dialog').boundingBox();assert.ok(bounds.x>=0&&bounds.x+bounds.width<=1024);await page.screenshot({path:path.join(out,'15-ai-dialog-1024.png')});await page.getByRole('dialog').getByRole('button',{name:/关\s*闭/}).click();return {dialog:bounds,inferenceNotStarted:true};
 });
 assert.deepEqual(report.errors,[]);assert.deepEqual(report.server500,[]);fs.writeFileSync(path.join(out,'data-final.json'),JSON.stringify(snap(),null,2));
}finally{await context.tracing.stop({path:path.join(out,'supplement-trace.zip')});await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
