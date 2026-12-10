// Production checks are read-only; tokens stay in memory, no trace/HAR or account writes.
const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict')
const out=process.env.QA_RELEASE_DIR;assert(out);const root=path.resolve(__dirname,'../..'),base='https://data.runtotech.com'
const result={checks:[],pageErrors:[],serverErrors:[],blockedWrites:[]};let browser;const sessions=[]
function account(admin){
 const code=`import json
from datetime import datetime,timedelta
from jose import jwt
from app.models.database import SessionLocal
from app.models.schemas import User
from app.core.config import settings
with SessionLocal() as db:
 users=db.query(User).filter(User.is_active==1).order_by(User.id).all()
 users=[u for u in users if ${admin?'u.is_admin==1':"u.is_admin!=1 and 'data_management' in (u.permissions or []) and not u.dispatch_export_categories"}]
 if not users:print('null')
 else:
  u=users[0]
  print(json.dumps({'token':jwt.encode({'sub':u.username,'exp':datetime.utcnow()+timedelta(minutes=20)},settings.SECRET_KEY,algorithm='HS256')}))
`
 return JSON.parse(cp.execFileSync('ssh',['-o','BatchMode=yes','root@39.107.251.184','docker exec -i ltdata-backend-1 python -'],{input:code,encoding:'utf8'}))
}
async function session(admin){const info=account(admin);if(!info)return null;const ctx=await browser.newContext({viewport:{width:1700,height:1050},acceptDownloads:true});const p=await ctx.newPage();sessions.push(ctx);p.setDefaultTimeout(30000);p.setDefaultNavigationTimeout(45000);await ctx.addInitScript(token=>localStorage.setItem('token',token),info.token);await ctx.route('**/api/**',route=>{const method=route.request().method();if(!['GET','HEAD','OPTIONS'].includes(method)){result.blockedWrites.push({method,path:new URL(route.request().url()).pathname});return route.abort()}return route.continue()});p.on('pageerror',e=>result.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)result.serverErrors.push({status:r.status(),path:new URL(r.url()).pathname})});return{p,ctx}}
async function api(p,url){return p.evaluate(async url=>{const r=await fetch(url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return{status:r.status,body:await r.json()}},url)}
async function check(name,fn){try{const evidence=await fn();result.checks.push({name,status:evidence?.notCovered?'not-covered':'passed',evidence});console.log(result.checks.at(-1).status.toUpperCase(),name)}catch(e){result.checks.push({name,status:'failed',error:e.message});throw e}finally{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(result,null,2))}}
async function shot(p,name){await p.screenshot({path:path.join(out,'production-'+name+'.png'),fullPage:true})}
(async()=>{
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true,args:['--disable-http2','--disable-quic']})
 const admin=await session(true);assert(admin);const p=admin.p
 await check('P01 管理员授权入口、字段与品类选项',async()=>{
  await p.goto(base+'/users');await p.getByText('分发结果下载品类',{exact:true}).first().waitFor();const users=await api(p,'/api/users');assert.equal(users.status,200);assert(users.body.data.every(u=>Array.isArray(u.dispatch_export_categories)))
  await p.getByRole('button',{name:/编辑/}).filter({visible:true}).first().click();const modal=p.getByRole('dialog');let accountType=modal.locator('.ant-form-item').filter({hasText:'账号类型'}).locator('.ant-select')
  // Viewing a normal account exposes the editable grant; never submit the dialog.
  if(await modal.getByText('管理员默认拥有全部目录权限和全部品类权限。',{exact:true}).count()){
   await modal.getByRole('button',{name:/取\s*消/}).click();const normal=users.body.data.find(u=>!u.is_admin);assert(normal)
   await p.getByRole('row').filter({has:p.getByText(normal.username,{exact:true})}).getByRole('button',{name:/编辑/}).click()
  }
  const field=p.getByRole('dialog').locator('.ant-form-item').filter({hasText:'分发结果下载品类'});await field.locator('.ant-select-selector').click();await p.locator('.ant-select-dropdown:visible .ant-select-item-option').first().waitFor();const count=await p.locator('.ant-select-dropdown:visible .ant-select-item-option').count();assert(count>0);await p.keyboard.press('Escape');await shot(p,'grant-editor');await p.getByRole('dialog').getByRole('button',{name:/取\s*消/}).click()
  return{grantFieldVisible:true,optionsAvailable:count,normalUsers:users.body.data.filter(u=>!u.is_admin).length,submitted:false}
 })
 await check('P02 管理员下载Tab与既有分发页',async()=>{
  await p.goto(base+'/dispatch');await p.getByRole('tab',{name:'分发结果下载',exact:true}).click();await p.getByRole('button',{name:'创建导出任务'}).waitFor();const jobs=await api(p,'/api/dispatch/export/jobs?page=1&page_size=10');assert.equal(jobs.status,200)
  for(const tab of ['分发管理','批量补分发','分发规则','规则命中核对']){await p.getByRole('tab',{name:tab,exact:true}).click();await p.locator('.ant-tabs-tabpane-active').waitFor()}
  assert.equal((await api(p,'/api/dispatch/rules')).status,200);assert.equal((await api(p,'/api/dispatch/batches')).status,200);await shot(p,'dispatch-tabs');return{allTabs:5,existingJobsVisible:true,submittedExports:0}
 })
 await check('P03 存量普通账号默认拒绝及后端边界',async()=>{
  const normal=await session(false);if(!normal)return{notCovered:true,reason:'No existing active data-management user without download grant'}
  await normal.p.goto(base+'/dispatch');await normal.p.getByRole('tab',{name:'分发管理',exact:true}).waitFor();assert.equal(await normal.p.getByRole('tab',{name:'分发结果下载',exact:true}).count(),0)
  assert.equal((await api(normal.p,'/api/dispatch/export/jobs')).status,403);assert.equal((await api(normal.p,'/api/dispatch/export/download/production-probe-missing-token')).status,403);assert.equal((await api(normal.p,'/api/users')).status,403);assert.equal((await api(normal.p,'/api/dispatch/rules')).status,200);await shot(normal.p,'normal-denied');return{downloadTabHidden:true,downloadMetadata:403,downloadRoute:403,userManagement:403,otherDispatchRoutes:200}
 })
 await check('P04 匿名下载与既有登录鉴权',async()=>{
  assert.equal((await p.request.get(base+'/api/dispatch/export/jobs')).status(),401);assert.equal((await p.request.get(base+'/api/dispatch/export/download/production-probe-missing-token')).status(),401);const me=await api(p,'/api/auth/me');assert.equal(me.status,200);assert(Array.isArray(me.body.data.dispatch_export_categories));return{anonymous:401,authenticatedProfile:200}
 })
 await check('P05 手册搜索、显示和实际下载一致',async()=>{
  await p.goto(base+'/manual');await p.getByRole('textbox',{name:'搜索使用手册'}).fill('分发结果下载品类');await p.getByText('按人员授权分发结果下载品类',{exact:true}).first().waitFor();await shot(p,'manual')
  const [download]=await Promise.all([p.waitForEvent('download'),p.getByRole('button',{name:/下载完整手册/}).click()]);const f=path.join(out,'production-manual.md');await download.saveAs(f);assert.equal(fs.readFileSync(f,'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'))
  return{manualMatchesReleasedSource:true}
 })
 await check('P06 无业务写入及页面/服务端异常',async()=>{assert.deepEqual(result.blockedWrites,[]);assert.deepEqual(result.pageErrors,[]);assert.deepEqual(result.serverErrors,[]);return{businessWrites:0,pageErrors:0,api5xx:0}})
})().catch(e=>{result.failure=e.stack;console.error(e);process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(result,null,2));for(const ctx of sessions)await ctx.close();if(browser)await browser.close()})
