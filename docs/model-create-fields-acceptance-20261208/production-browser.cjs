// Read-only formal acceptance: block every non-GET API request, no production traces.
const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_RELEASE_DIR||path.join(root,'outputs/model-create-fields-release-20261208'),base='https://data.runtotech.com';
const before=JSON.parse(fs.readFileSync(path.join(out,'production-before.json'))),results={checks:[],pageErrors:[],serverErrors:[],blockedWrites:[]},contexts=[];let browser,page;
function account(admin){const code=`from datetime import datetime,timedelta
import json
from jose import jwt
from app.models.database import SessionLocal
from app.models.schemas import User
from app.core.config import settings
with SessionLocal() as db:
 users=db.query(User).filter(User.is_active==1).order_by(User.id).all()
 choices=[u for u in users if ${admin?'u.is_admin':"not u.is_admin and 'processing_workbench' in (u.permissions or []) and 'data_management' in (u.permissions or []) and u.category_permissions"}]
 if not choices: print('null')
 else:
  u=choices[0]
  token=jwt.encode({'sub':u.username,'exp':datetime.utcnow()+timedelta(minutes=30)},settings.SECRET_KEY,algorithm='HS256')
  print(json.dumps({'token':token,'categories':u.category_permissions or []}))
`;return JSON.parse(cp.execFileSync('ssh',['-o','BatchMode=yes','root@39.107.251.184','docker exec -i ltdata-backend-1 python -'],{input:code,encoding:'utf8'}));}
async function context(admin){const info=account(admin);if(!info)return null;const c=await browser.newContext({viewport:{width:1600,height:1100},acceptDownloads:true});contexts.push(c);await c.addInitScript(token=>localStorage.setItem('token',token),info.token);await c.route('**/api/**',r=>{if(!['GET','HEAD','OPTIONS'].includes(r.request().method())){results.blockedWrites.push({method:r.request().method(),path:new URL(r.request().url()).pathname});return r.abort();}return r.continue();});const p=await c.newPage();p.setDefaultTimeout(25000);p.setDefaultNavigationTimeout(45000);p.on('pageerror',e=>results.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)results.serverErrors.push({path:new URL(r.url()).pathname,status:r.status()});});return{p,info};}
async function api(url,p=page){return p.evaluate(async url=>{const r=await fetch(url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return{status:r.status,body:await r.json()};},url);}
async function definitions(code,p=page){const fields=[];let loaded=0;for(let n=1;;n++){const r=await api(`/api/metadata?category_code=${encodeURIComponent(code)}&page_size=200&page=${n}`,p);assert.equal(r.status,200);loaded+=r.body.items.length;fields.push(...r.body.items.filter(f=>f.category_code===code));if(loaded>=r.body.total||!r.body.items.length)return fields;}}
const modal=()=>page.getByRole('dialog').filter({has:page.getByText('品类属性 / 品类字段要求',{exact:true})});
const field=name=>modal().getByLabel(name,{exact:true});
async function choose(control,label){await control.locator('xpath=ancestor::div[contains(@class,"ant-select-selector")]').click();await control.fill(label);await page.locator('.ant-select-dropdown:visible').getByText(label,{exact:true}).click();await page.locator('.ant-select-dropdown:visible').waitFor({state:'hidden'});}
async function cancel(){await modal().getByRole('button',{name:/^取\s*消$/}).click();await modal().waitFor({state:'hidden'});}
async function open(category){await page.goto(base+'/models');await page.getByRole('button',{name:/新增型号/}).click();await modal().waitFor();if(category)await choose(field('品类'),category);}
async function check(name,fn){try{const evidence=await fn();results.checks.push({name,status:evidence?.notCovered?'not-covered':'passed',evidence});console.log(results.checks.at(-1).status.toUpperCase(),name);}catch(error){results.checks.push({name,status:'failed',error:error.message});await page.screenshot({path:path.join(out,'production-failure.png')});throw error;}finally{fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(results,null,2));}}
(async()=>{browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});try{
page=(await context(true)).p;await page.goto(base+'/manual');const categories=(await api('/api/categories')).body;const label=code=>{const c=categories.find(c=>c.code===code);assert.ok(c);return`${c.name}（${c.code}）`;};const hp=await definitions('headphone');const job=before.sample_jobs.find(j=>j.category_code==='headphone');
await check('01 正式耳机定义与新建字段一致，wearing_type仍必填',async()=>{
 assert.ok(hp.some(s=>s.spec_name==='wearing_type'&&s.required));await open(label('headphone'));await field('wearing_type').waitFor();assert.equal(await modal().locator('[id^="spec_values_"]').count(),hp.length);assert.match(await modal().locator('label[for=spec_values_wearing_type]').getAttribute('class'),/ant-form-item-required/);await modal().getByText('型号信息',{exact:true}).click();await page.screenshot({path:path.join(out,'production-headphone-fields.png')});return{fields:hp.length,wearingTypeRequired:true};
});
await check('02 正式必填空值和纯空格阻止提交，不创建型号',async()=>{
 const button=modal().getByRole('button',{name:/^创\s*建$/});await button.click();await modal().getByText('请填写wearing_type',{exact:true}).waitFor();await field('wearing_type').fill('   ');await button.click();await modal().getByText('请填写wearing_type',{exact:true}).waitFor();assert.deepEqual(results.blockedWrites,[]);await cancel();return{createCalls:0};
});
await check('03 正式切类及取消重开清除旧规格，字段重新加载',async()=>{
 const tablet=await definitions('tablet');assert.ok(tablet.length);await open(label('headphone'));await field('wearing_type').fill('LOCAL-UNSAVED');if(hp.some(s=>s.spec_name==='anc'))await field('anc').fill('LOCAL-UNSAVED');await choose(field('品类'),label('tablet'));await field(tablet[0].spec_name).waitFor();assert.equal(await modal().locator('[id^="spec_values_"]').count(),tablet.length);await choose(field('品类'),label('headphone'));await field('wearing_type').waitFor();assert.equal(await field('wearing_type').inputValue(),'');if(hp.some(s=>s.spec_name==='anc'))assert.equal(await field('anc').inputValue(),'');await cancel();await open(label('headphone'));await field('wearing_type').waitFor();assert.equal(await field('wearing_type').inputValue(),'');await cancel();return{headphoneFields:hp.length,tabletFields:tablet.length,staleValues:0};
});
await check('04 正式清洗型号分组新建显示字段并保留延后开关',async()=>{
 if(!job)return{notCovered:true,reason:'No sampled existing headphone job; isolation covers this entry'};
 await page.goto(base+`/match?job_id=${job.id}&view=models`);const row=page.locator('.ant-table-tbody > tr[data-row-key]').first();await row.getByRole('button',{name:/^(选择型号|更换型号)$/}).click();await page.getByRole('dialog').getByRole('button',{name:/新建型号/}).click();await modal().waitFor();assert.equal(await modal().getByRole('checkbox',{name:'现在同时填写型号属性'}).isChecked(),false);await modal().getByRole('button',{name:'仅保存型号',exact:true}).waitFor();await modal().getByRole('checkbox',{name:'现在同时填写型号属性'}).check();await field('wearing_type').waitFor();assert.equal(await modal().locator('[id^="spec_values_"]').count(),hp.length);await cancel();return{job:job.id,fields:hp.length,submitted:false};
});
await check('05 正式商品单条及批量新建字段入口可用，只查看取消',async()=>{
 let active;for(const j of before.sample_jobs.filter(j=>j.category_code==='headphone')){const s=await api(`/api/match/${j.id}/summary`);if(s.status===200&&s.body.pending>0){active=j;break;}}
 if(!active)return{notCovered:true,reason:'No sampled headphone job with pending records; positive entry covered in isolation'};
 const items=await api(`/api/match/${active.id}/pending?status=pending&page_size=1`);assert.equal(items.status,200);await page.goto(base+`/match?job_id=${active.id}`);await page.getByRole('tab',{name:/^待确认/}).click();await page.getByText(items.body.items[0].item_name,{exact:true}).first().click();await page.getByRole('button',{name:/新建型号/}).click();await modal().getByRole('checkbox',{name:'现在同时填写型号属性'}).check();await field('wearing_type').waitFor();await cancel();
 await page.locator('.ant-list-item input[type=checkbox]').first().check();await page.getByRole('button',{name:/一键确认/}).click();await page.getByRole('dialog').getByRole('button',{name:/新建型号/}).click();await modal().getByRole('checkbox',{name:'现在同时填写型号属性'}).check();await field('wearing_type').waitFor();await cancel();return{job:active.id,single:true,batch:true,submitted:false};
});
await check('06 正式手册搜索显示和完整下载一致，1024布局可用',async()=>{
 await page.setViewportSize({width:1024,height:1000});await page.goto(base+'/manual');await page.getByRole('textbox',{name:'搜索使用手册'}).fill('wearing_type');await page.locator('#models').getByText('手动新建型号与品类属性',{exact:true}).waitFor();const wait=page.waitForEvent('download');await page.getByRole('button',{name:'下载完整手册'}).click();const d=await wait;await d.saveAs(path.join(out,'production-manual.md'));assert.equal(fs.readFileSync(path.join(out,'production-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth),1024);await page.screenshot({path:path.join(out,'production-manual-1024.png')});return{exactDownload:true,viewport:1024,filename:d.suggestedFilename()};
});
await check('07 正式受限品类及匿名边界保持',async()=>{
 const restricted=await context(false);let scope={notCovered:true,reason:'No existing restricted account with both required modules'};
 if(restricted){const original=page;page=restricted.p;await page.goto(base+'/manual');const visible=(await api('/api/categories')).body;const allowed=visible.find(c=>restricted.info.categories.includes(c.code));const forbidden=categories.find(c=>!restricted.info.categories.some(code=>code.includes(c.code)));assert.ok(allowed&&forbidden);const hidden=await definitions(forbidden.code);assert.deepEqual(hidden,[]);await open();await field('品类').locator('xpath=ancestor::div[contains(@class,"ant-select-selector")]').click();await field('品类').fill(`${forbidden.name}（${forbidden.code}）`);assert.equal(await page.locator('.ant-select-dropdown:visible').getByText(`${forbidden.name}（${forbidden.code}）`,{exact:true}).count(),0);await field('品类').fill(`${allowed.name}（${allowed.code}）`);await page.locator('.ant-select-dropdown:visible').getByText(`${allowed.name}（${allowed.code}）`,{exact:true}).click();const expected=await definitions(allowed.code);if(expected.length)await field(expected[0].spec_name).waitFor();await cancel();scope={restrictedCategoryBoundary:true,hiddenDefinitions:0};page=original;}
 const c=await browser.newContext();contexts.push(c);const p=await c.newPage();await p.goto(base+'/login');const statuses=await p.evaluate(async()=>Promise.all(['/api/metadata?category_code=headphone','/api/models'].map(async u=>(await fetch(u)).status)));assert.deepEqual(statuses,[401,401]);return{...scope,anonymous:statuses};
});
await check('08 正式写入及页面异常审计',async()=>{assert.deepEqual(results.blockedWrites,[]);assert.deepEqual(results.pageErrors,[]);assert.deepEqual(results.serverErrors,[]);return{businessWriteRequests:0,pageErrors:0,server500:0};});
}finally{for(const c of contexts)await c.close();await browser.close();}})().catch(error=>{console.error(error);process.exitCode=1});
