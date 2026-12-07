const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict');
const out=__dirname,root=path.resolve(out,'../..'),env=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))),ai=env.ids.ai;
const python=path.join(root,'backend/.venv/bin/python'),snap=()=>JSON.parse(cp.execFileSync(python,[path.join(out,'snapshot.py')],{encoding:'utf8'}));
let browser,context,page;const contexts=[],report={checks:[],pageErrors:[],server500:[]};
if(process.env.QA_BROWSER_FROM){const old=JSON.parse(fs.readFileSync(path.join(out,'browser-results.json')));report.checks=old.checks.filter(c=>c.status==='passed');}
const save=()=>fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2));
async function check(name,action){if(process.env.QA_BROWSER_FROM&&Number(name.slice(0,2))<Number(process.env.QA_BROWSER_FROM))return;report.checks=report.checks.filter(c=>c.name!==name);try{report.checks.push({name,status:'passed',evidence:await action()});console.log('PASS',name);}catch(e){report.checks.push({name,status:'failed',error:e.stack});if(page){await page.screenshot({path:path.join(out,'failure.png')});fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText());}throw e;}finally{save();}}
async function login(user){const c=await browser.newContext({acceptDownloads:true,viewport:{width:1550,height:1100}});contexts.push({c,user});await c.tracing.start({screenshots:true,snapshots:true});const p=await c.newPage();p.setDefaultTimeout(20000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.status()===500)report.server500.push(r.url());});await p.goto(env.url+'/login');await p.getByPlaceholder('用户名').fill(user);await p.getByPlaceholder('密码').fill('LocalAudit123!');await p.getByRole('button',{name:'登 录'}).click();await p.waitForURL(u=>u.pathname!='/login');return p;}
async function api(method,url,body,p=page){return p.evaluate(async({method,url,body})=>{const r=await fetch(url,{method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:body===undefined?undefined:JSON.stringify(body)});return {status:r.status,body:await r.json()};},{method,url,body});}
function row(id){return snap().matches.find(r=>r.id===id)}
function inspectXlsx(file){return JSON.parse(cp.execFileSync(python,['-c','import json,sys;from openpyxl import load_workbook;w=load_workbook(sys.argv[1],data_only=True,read_only=True);print(json.dumps({s.title:list(s.values) for s in w},ensure_ascii=False,default=str))',file],{encoding:'utf8'}));}
(async()=>{browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});page=await login('audit_admin');try{
 await check('01 实际勾选并批量调用真实DS4.1：明确型号确认，含糊标题保留',async()=>{
  if(process.env.QA_BROWSER_RESUME==='1'){assert.equal(row(ai.rows[0]).match_status,'ai_confirmed');assert.equal(row(ai.rows[1]).match_status,'pending');assert.equal(row(ai.rows[2]).match_status,'ai_confirmed');return {evidence:'initial-audit_admin-trace.zip / 01-ai-batch.png; first real batch completed, resumed after close-selector correction',rows:ai.rows.map(row)}}
  fs.writeFileSync(path.join(out,'data-before.json'),JSON.stringify(snap(),null,2));
  await page.goto(env.url+'/match?job_id='+ai.job);await page.getByText('模型复核候选',{exact:true}).waitFor();
  await page.getByRole('button',{name:'勾选当前页',exact:true}).click();await page.getByRole('button',{name:'模型确认已选（3）',exact:true}).click();
  await page.getByRole('dialog').getByRole('button',{name:'开始模型确认',exact:true}).click();
  await page.getByRole('dialog').getByText('3 / 3',{exact:true}).waitFor({timeout:180000});
  assert.equal(row(ai.rows[0]).match_status,'ai_confirmed');assert.equal(row(ai.rows[1]).match_status,'pending');assert.equal(row(ai.rows[2]).match_status,'ai_confirmed');
  assert.equal(snap().mappings.length,JSON.parse(fs.readFileSync(path.join(out,'data-before.json'))).mappings.length);
  assert.match(await page.getByRole('dialog').innerText(),/保留待处理/);await page.screenshot({path:path.join(out,'01-ai-batch.png')});
  await page.getByRole('dialog').getByRole('button',{name:/关\s*闭/}).click();return ai.rows.map(row);
 });
 await check('02 模型确认独立分组、来源、理由和型号视图一致',async()=>{
  await page.goto(env.url+'/match?job_id='+ai.job);await page.getByRole('tab',{name:/^模型确认/}).click();await page.getByText('模型验收品牌 Nova A1 8+256 平板',{exact:true}).first().click();
  await page.getByText(/DS4.1模型确认/).first().waitFor();await page.screenshot({path:path.join(out,'02-ai-group.png')});
  const s=await api('GET',`/api/match/${ai.job}/summary`);assert.equal(s.body.ai_confirmed,2);assert.equal(s.body.confirmed,0);
  await page.goto(env.url+`/match?job_id=${ai.job}&view=models&model_status=ai_confirmed`);await page.getByRole('table').last().waitFor();assert.match(await page.locator('body').innerText(),/模型确认/);
  const groups=await api('GET',`/api/match/${ai.job}/model-review?status=ai_confirmed`);assert.equal(groups.body.items[0].item_count,2);return s.body;
 });
 await check('03 从真实页面发布到分析库，并重复发布不重复',async()=>{
  await page.goto(env.url+'/match?job_id='+ai.job);await page.getByRole('button',{name:/发布到分析库/}).waitFor();
  const wait=page.waitForResponse(r=>r.url().endsWith('/api/publish/run')&&r.request().method()==='POST');await page.getByRole('button',{name:/发布到分析库/}).click();const r=await wait;assert.equal(r.status(),200);assert.equal((await r.json()).data.published_count,2);
  assert.equal(snap().published.filter(r=>r.clean_job_id===ai.job).length,2);
  const r2=await api('POST','/api/publish/run',{clean_job_id:ai.job});assert.equal(r2.status,200);assert.equal(snap().published.filter(r=>r.clean_job_id===ai.job).length,2);return r2.body;
 });
 await check('04 当前任务真实下载包含模型确认和待处理分Sheet',async()=>{
  const wait=page.waitForEvent('download',{timeout:60000});await page.getByRole('button',{name:/导出$/}).click();const d=await wait,file=path.join(out,'task-export.xlsx');await d.saveAs(file);const book=inspectXlsx(file);fs.writeFileSync(path.join(out,'task-export-data.json'),JSON.stringify(book,null,2));
  const text=JSON.stringify(book);assert.match(text,/Nova A1 8\+256/);assert.match(text,/容量及代际未知/);return {sheets:Object.keys(book),file:d.suggestedFilename()};
 });
 await check('05 匹配结果模型确认筛选及实际下载',async()=>{
  await page.goto(env.url+`/match-results?job_id=${ai.job}`);await page.getByRole('tab',{name:/^模型确认/}).click();await page.getByRole('table').last().waitFor();
  const data=await api('GET',`/api/match/reviewed?tab=ai_confirmed&clean_job_id=${ai.job}`);assert.equal(data.body.total,2);
  const wait=page.waitForEvent('download');await page.getByRole('button',{name:/下\s*载$/}).click();const d=await wait,file=path.join(out,'ai-reviewed.xlsx');await d.saveAs(file);assert.match(JSON.stringify(inspectXlsx(file)),/Nova A1 8\+256/);return {total:data.body.total,filename:d.suggestedFilename()};
 });
 await check('06 撤销真实模型确认后恢复待处理，发布数据须显式重新发布',async()=>{
  await page.goto(env.url+'/match?job_id='+ai.job);await page.getByRole('tab',{name:/^模型确认/}).click();await page.getByText('模型验收品牌 Nova A1 8+256 另一条平板',{exact:true}).first().click();
  await page.getByRole('button',{name:/撤\s*销/}).click();const wait=page.waitForResponse(r=>r.url().endsWith(`/items/${ai.rows[2]}/revert`));await page.locator('.ant-popover:visible').getByRole('button',{name:/撤\s*销/}).click();assert.equal((await wait).status(),200);assert.equal(row(ai.rows[2]).match_status,'pending');assert.equal(snap().published.filter(r=>r.clean_job_id===ai.job).length,2);return row(ai.rows[2]);
 });
 await check('07 真实上游响应晚到：期间人工改选，模型不得覆盖',async()=>{
  for(const n of ['response-paused','release-ai-response'])fs.rmSync(path.join(out,n),{force:true});fs.writeFileSync(path.join(out,'pause-ai-response'),'armed');
  const second=await contextFor(page);const pending=api('POST',`/api/match/ai/confirm/${ai.rows[2]}`,undefined,second);
  const deadline=Date.now()+30000;while(!fs.existsSync(path.join(out,'response-paused'))&&Date.now()<deadline)await new Promise(r=>setTimeout(r,50));assert.ok(fs.existsSync(path.join(out,'response-paused')),'real upstream response was not reached');
  const manual=await api('PUT',`/api/match/confirm/${ai.rows[2]}`,{model_id:ai.other_model});assert.equal(manual.status,200);fs.writeFileSync(path.join(out,'release-ai-response'),'release');const late=await pending;assert.equal(late.status,409);assert.equal(row(ai.rows[2]).matched_by,'manual');assert.equal(row(ai.rows[2]).model_id,ai.other_model);
  fs.rmSync(path.join(out,'pause-ai-response'));await second.close();return {late,manual:row(ai.rows[2])};
 });
 await check('08 必填属性未齐：真实模型仅进入待补属性，发布跳过',async()=>{
  const missing=env.ids.ai_incomplete;await page.goto(env.url+'/match?job_id='+missing.job);await page.getByRole('button',{name:'勾选当前页',exact:true}).click();await page.getByRole('button',{name:'模型确认已选（1）',exact:true}).click();await page.getByRole('dialog').getByRole('button',{name:'开始模型确认',exact:true}).click();await page.getByRole('dialog').getByText('1 / 1',{exact:true}).waitFor({timeout:90000});assert.equal(row(missing.row).match_status,'attrs_pending');await page.getByRole('dialog').getByRole('button',{name:/关\s*闭/}).click();
  const publish=await api('POST','/api/publish/run',{clean_job_id:missing.job});assert.equal(publish.body.data.published_count,0);assert.equal(snap().published.filter(r=>r.clean_job_id===missing.job).length,0);return {row:row(missing.row),publish:publish.body};
 });
 await check('09 模块和品类权限、匿名、重复提交边界',async()=>{
  const processor=await login('audit_processor'),none=await login('audit_none'),tablet=await login('audit_tablet');const before=snap();
  assert.equal((await api('POST',`/api/match/ai/confirm/${ai.rows[0]}`,undefined,processor)).status,409);
  assert.equal((await api('POST',`/api/match/ai/confirm/${env.ids.ai_incomplete.row}`,undefined,tablet)).status,404);
  assert.equal((await api('POST',`/api/match/ai/confirm/${ai.rows[1]}`,undefined,none)).status,403);
  assert.equal((await api('POST','/api/publish/run',{clean_job_id:ai.job},processor)).status,403);
  const anon=await browser.newContext(),p=await anon.newPage();await p.goto(env.url+'/login');assert.equal((await p.evaluate(async url=>(await fetch(url,{method:'POST'})).status,`/api/match/ai/confirm/${ai.rows[1]}`)),401);await anon.close();assert.deepEqual(snap(),before);return {repeated:409,crossCategory:404,module:403,publish:403,anonymous:401};
 });
 await check('10 手册新旧搜索、实际下载逐字一致及1024展示',async()=>{
  await page.goto(env.url+'/manual');const input=page.getByRole('textbox',{name:'搜索使用手册'});await input.fill('模型确认');await page.locator('#ai-model-confirm-title').waitFor();const wait=page.waitForEvent('download');await page.getByRole('button',{name:'下载完整手册'}).click();const d=await wait,file=path.join(out,'manual.md');await d.saveAs(file);assert.equal(fs.readFileSync(file,'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));
  await input.fill('型号管理');await page.locator('#models-title').waitFor();await input.fill('zzzz不存在');await page.getByText('没有找到相关章节，试试更短的关键词').waitFor();await page.getByRole('button',{name:'清空搜索，查看完整手册'}).click();await input.fill('候选型号');await page.setViewportSize({width:1024,height:1000});const layout=await page.evaluate(()=>[innerWidth,document.documentElement.scrollWidth]);assert.equal(layout[0],layout[1]);await page.screenshot({path:path.join(out,'10-manual-1024.png')});return {exactDownload:true,layout};
 });
 assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.server500,[]);fs.writeFileSync(path.join(out,'data-after.json'),JSON.stringify(snap(),null,2));
}finally{for(const{c,user}of contexts){await c.tracing.stop({path:path.join(out,user+'-trace.zip')});await c.close();}await browser.close();}})().catch(e=>{console.error(e);process.exitCode=1;});
async function contextFor(p){const second=await p.context().newPage();await second.goto(env.url+'/manual');return second;}
