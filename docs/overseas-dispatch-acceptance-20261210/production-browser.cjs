// Production read-only acceptance. Tokens remain in memory; no trace/HAR or business mutations.
const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict')
const root=path.resolve(__dirname,'../..'),out=process.env.QA_RELEASE_DIR,base='https://data.runtotech.com';assert(out)
const before=JSON.parse(fs.readFileSync(path.join(out,'overseas-before.json'))),target=before.files[0],key=target.batch_key,expectedTotal=before.files.reduce((s,f)=>s+f.sources.reduce((n,r)=>n+r.n,0),0),ruleId=before.rules[0].id
const report={checks:[],pageErrors:[],serverErrors:[],blockedWrites:[]};let browser,admin,limited;const sessions=[]
function remote(code){return JSON.parse(cp.execFileSync('ssh',['-o','BatchMode=yes','39.107.251.184','docker exec -i ltdata-backend-1 python -'],{input:code,encoding:'utf8'}))}
function account(admin){return remote(`import json
from datetime import datetime,timedelta
from jose import jwt
from app.models.database import SessionLocal
from app.models.schemas import User
from app.core.config import settings
with SessionLocal() as db:
 users=db.query(User).filter(User.is_active==1).order_by(User.id).all()
 users=[u for u in users if ${admin?'u.is_admin':"not u.is_admin and 'data_management' in (u.permissions or []) and u.category_permissions"}]
 if not users:print('null')
 else:
  users.sort(key=lambda u:0 if 'airpurifier' in (u.category_permissions or []) else 1)
  u=users[0]
  print(json.dumps({'token':jwt.encode({'sub':u.username,'exp':datetime.utcnow()+timedelta(minutes=30)},settings.SECRET_KEY,algorithm='HS256'),'categories':u.category_permissions or []}))
`)}
async function session(isAdmin){const info=account(isAdmin);if(!info)return null;const ctx=await browser.newContext({viewport:{width:1810,height:1080},acceptDownloads:true});await ctx.addInitScript(token=>localStorage.setItem('token',token),info.token);await ctx.route('**/api/**',r=>{if(!['GET','HEAD','OPTIONS'].includes(r.request().method())){report.blockedWrites.push({method:r.request().method(),path:new URL(r.request().url()).pathname});return r.abort()}return r.continue()});const p=await ctx.newPage();p.setDefaultTimeout(25000);p.setDefaultNavigationTimeout(45000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push({path:new URL(r.url()).pathname,status:r.status()})});const s={ctx,p,info};sessions.push(s);return s}
async function api(p,url){return p.evaluate(async url=>{const r=await fetch(url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return{status:r.status,body:await r.json()}},url)}
async function go(p,url){await p.goto(base+url,{waitUntil:'domcontentloaded'})}
async function shot(p,name){await p.waitForTimeout(200);await p.screenshot({path:path.join(out,'production-'+name+'.png'),fullPage:true})}
async function check(name,fn){try{const evidence=await fn();report.checks.push({name,status:'passed',evidence});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.message});throw e}finally{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(report,null,2))}}
const active=p=>p.locator('.ant-tabs-tabpane-active')
async function tab(p,name){await p.getByRole('tab',{name,exact:true}).click()}
async function select(p,c,label){const multi=(await c.getAttribute('class')).includes('ant-select-multiple');await c.locator('.ant-select-selector').click();const option=p.locator('.ant-select-dropdown:visible').getByText(label,{exact:true});if(!await option.isVisible())await c.getByRole('combobox').fill(label);await option.click();if(multi)await p.keyboard.press('Escape')}
(async()=>{browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-http2','--disable-quic']});admin=await session(true);const p=admin.p;await go(p,'/dispatch')
 await check('P01 正式整批零命中状态与原批次可见',async()=>{const row=p.locator('tr[data-row-key="batch-'+key+'"]');await row.getByText('已执行（零命中）',{exact:true}).waitFor();const batches=(await api(p,'/api/dispatch/batches')).body;const latest=batches.filter(b=>b.batch_key===key).sort((a,b)=>b.id-a.id)[0];assert.equal(latest.dispatched_rows,0);assert.equal(latest.total_rows,expectedTotal);await row.getByRole('button',{name:'查看明细',exact:true}).click();await p.getByRole('dialog',{name:'分发明细',exact:true}).waitFor();await shot(p,'01-zero-details');await p.getByRole('dialog',{name:'分发明细',exact:true}).getByRole('button',{name:'Close',exact:true}).click();return{batch:latest.id,rawRows:expectedTotal,status:'done',assigned:0}})
 await check('P02 正式批量补分发可选到原海外批次',async()=>{await tab(p,'批量补分发');for(const b of target.batches)await active(p).locator('tr[data-row-key="'+b.id+'"]').waitFor();await shot(p,'02-redispatch');return{visibleBatches:target.batches.map(b=>b.id),submitted:false}})
 await check('P03 虾皮空气净化器规则零命中仍展示，月份与SQL一致',async()=>{await tab(p,'规则命中核对');await select(p,active(p).locator('.ant-select').nth(2),'空气净化器');await select(p,active(p).locator('.ant-select').nth(3),'虾皮');for(const f of before.files){const month=String(f.sources[0].month);await select(p,active(p).locator('.ant-select').nth(1),month.slice(0,4)+'-'+month.slice(4))}for(const f of before.files){const month=f.sources[0].month;await active(p).locator('tr[data-row-key="'+month+'-0-airpurifier-shopee-'+ruleId+'"]').getByText('零命中',{exact:true}).waitFor()}const q=before.files.map(f=>'months='+f.sources[0].month).join('&');const started=Date.now();const r=await api(p,'/api/dispatch/rule-coverage?'+q+'&category_codes=airpurifier&platforms=shopee');const apiMs=Date.now()-started;assert.equal(r.status,200);assert.equal(r.body.total,3);assert(r.body.rows.every(r=>r.rule_id===ruleId&&r.assigned_count===0));await shot(p,'03-coverage');return{ruleId,months:r.body.rows.map(r=>r.month),rows:3,existingResults:0,apiMs}})
 await check('P04 正式2645行只读规则计算，无入库改写',async()=>{const match=remote(`import json
from types import SimpleNamespace
from app.models.database import SessionLocal
from app.models.schemas import UploadFileRecord,RawDataRecord,DispatchRule
from app.api.dispatch_api import _filename_category_names,_rule_matches
with SessionLocal() as db:
 ids=${JSON.stringify(before.files.map(f=>f.id))}
 names=_filename_category_names(db,ids);rule=db.get(DispatchRule,${ruleId});counts={};blank=0
 fields=['id','file_id','platform','source_category_code','source_category_name','category_lv0','category_lv1','category_lv2','category_lv3','category_lv4','category_lv5','item_name']
 for row in db.query(*[getattr(RawDataRecord,f) for f in fields]).filter(RawDataRecord.file_id.in_(ids)).all():
  data=dict(row._mapping)
  if not data['source_category_name']:
   blank+=1;data['source_category_name']=names.get(row.file_id)
  if _rule_matches(SimpleNamespace(**data),rule):counts[str(row.file_id)]=counts.get(str(row.file_id),0)+1
 print(json.dumps({'matchedByFile':counts,'blankSourceRows':blank,'inserts':0,'updates':0}))
`);assert.equal(Object.values(match.matchedByFile).reduce((a,b)=>a+b,0),expectedTotal);assert.equal(match.blankSourceRows,expectedTotal);for(const f of before.files)assert.equal(match.matchedByFile[String(f.id)],f.sources.reduce((s,r)=>s+r.n,0));return match})
 await check('P05 原始数据、已有规则及国内分发入口关联读取',async()=>{const counts=[];for(const f of before.files){const r=await api(p,'/api/rawdata?file_id='+f.id+'&page_size=1');assert.equal(r.status,200);assert.equal(r.body.total,f.sources.reduce((s,r)=>s+r.n,0));counts.push({file:f.id,rows:r.body.total})}await tab(p,'分发规则');await select(p,active(p).locator('.ant-select').first(),'虾皮');await active(p).locator('tr[data-row-key="'+ruleId+'"]').waitFor();await shot(p,'05-rules');await tab(p,'分发结果下载');await active(p).getByRole('button',{name:/创建导出任务/}).waitFor();return{rawFileCounts:counts,rulePresent:true,existingExportTab:true}})
 await check('P06 正式手册搜索、显示、下载与提交版本一致',async()=>{await go(p,'/manual');const box=p.getByRole('textbox',{name:'搜索使用手册'});await box.fill('海外空气净化器');await p.getByText('海外空气净化器分发与零命中排查',{exact:true}).waitFor();await shot(p,'06-manual');const[d]=await Promise.all([p.waitForEvent('download'),p.getByRole('button',{name:/下载完整手册/}).click()]);await d.saveAs(path.join(out,'production-manual.md'));assert.equal(fs.readFileSync(path.join(out,'production-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));await box.fill('TT销量榜');await p.getByText('TK（TikTok）FastMoss月榜上传',{exact:true}).waitFor();await box.fill('按产品系列搜索与查看型号属性');await p.getByText('按产品系列搜索与查看型号属性',{exact:true}).waitFor();return{manualExact:true,oldGuidesPreserved:true}})
 await check('P07 既有受限账号和匿名边界',async()=>{limited=await session(false);let limitedResult={covered:false,reason:'无既有受限账号'};if(limited){await go(limited.p,'/dispatch');const q=before.files.map(f=>'months='+f.sources[0].month).join('&');const r=await api(limited.p,'/api/dispatch/rule-coverage?'+q+'&category_codes=airpurifier&platforms=shopee');assert.equal(r.status,200);const allowed=limited.info.categories.includes('airpurifier');assert.equal(r.body.total,allowed?3:0);const batch=(await api(limited.p,'/api/dispatch/batches')).body;for(const b of target.batches)assert(batch.some(x=>x.id===b.id));limitedResult={covered:true,hasAirpurifier:allowed,rows:r.body.total,zeroBatchesVisible:true}}const anon=await p.request.get(base+'/api/dispatch/batches');assert.equal(anon.status(),401);return{limited:limitedResult,anonymous:401}})
 await check('P08 正式只读及页面异常审计',async()=>{assert.deepEqual(report.blockedWrites,[]);assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{businessWrites:0,pageErrors:0,server500:0}})
})().catch(async e=>{report.failure=e.stack;console.error(e);if(admin)await shot(admin.p,'failure').catch(()=>{});process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(report,null,2));for(const s of sessions)await s.ctx.close();if(browser)await browser.close()})
