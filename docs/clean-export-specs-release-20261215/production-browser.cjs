// Real production verification: exactly one authorized task export, all other business writes blocked.
// Production tokens remain in memory; no HAR or trace is recorded.
const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),cp=require('node:child_process'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_RELEASE_DIR;assert(out);const base='https://data.runtotech.com';
const report={observedAt:new Date().toISOString(),checks:[],pageErrors:[],serverErrors:[],blockedWrites:[],exportRequests:0};let browser,context,page;
const save=()=>fs.writeFileSync(path.join(out,'production-browser-results.json'),JSON.stringify(report,null,2));
async function check(name,fn){try{report.checks.push({name,status:'passed',evidence:await fn()});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.stack});throw e}finally{save()}}
async function api(url){return page.evaluate(async url=>{const r=await fetch(url,{headers:{Authorization:'Bearer '+localStorage.getItem('token')}});return{status:r.status,data:await r.json()}},url)}
function workbook(file){return JSON.parse(cp.execFileSync(process.env.QA_PYTHON||path.join(root,'backend/.venv/bin/python'),['-c',`import openpyxl,json,sys
w=openpyxl.load_workbook(sys.argv[1],read_only=True);o={}
for s in w:
 rows=iter(s.values);h=next(rows);count=0;sample=[];missing={k:0 for k in ['续航方式','人员检测','人脸识别','指静脉','掌静脉'] if k in h}
 for values in rows:
  row=dict(zip(h,values));count+=1
  for k in missing:
   if row[k] in (None,''):missing[k]+=1
  if str(row.get('宝贝ID',row.get('商品ID')))=='618537335558':sample.append(row)
 o[s.title]={'headers':h,'rows':count,'sample':sample,'missing':missing}
w.close();print(json.dumps(o,ensure_ascii=False,default=str))`,file],{encoding:'utf8'}))}
(async()=>{
 const token=cp.execFileSync('ssh',['-o','BatchMode=yes','39.107.251.184','docker exec -i ltdata-backend-1 python -'],{encoding:'utf8',input:`from datetime import datetime,timedelta
from jose import jwt
from app.models.database import SessionLocal
from app.models.schemas import User
from app.core.config import settings
with SessionLocal() as db:
 u=db.query(User).filter(User.is_active==1,User.is_admin==1).first()
 print(jwt.encode({'sub':u.username,'exp':datetime.utcnow()+timedelta(minutes=15)},settings.SECRET_KEY,algorithm='HS256'))
`}).trim();
 browser=await chromium.launch({headless:true,executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'});context=await browser.newContext({viewport:{width:1680,height:1050},acceptDownloads:true});await context.addInitScript(t=>localStorage.setItem('token',t),token);
 await context.route('**/api/**',async route=>{const r=route.request(),u=new URL(r.url());if(['GET','HEAD','OPTIONS'].includes(r.method()))return route.continue();if(r.method()==='POST'&&u.pathname==='/api/export'){const b=r.postDataJSON();if(b.clean_job_id===474&&b.filename_prefix==='匹配结果'&&report.exportRequests===0){report.exportRequests++;save();return route.continue()}}report.blockedWrites.push({method:r.method(),path:u.pathname});save();return route.abort()});
 page=await context.newPage();page.setDefaultTimeout(30000);page.on('pageerror',e=>report.pageErrors.push(e.message));page.on('response',r=>{if(new URL(r.url()).pathname.startsWith('/api/')&&r.status()>=500)report.serverErrors.push({status:r.status(),path:new URL(r.url()).pathname.replace(/\/download\/[^/]+/,'/download/[redacted]')})});
 await check('P01 正式任务474、属性管理值与完成状态',async()=>{await page.goto(base+'/match?job_id=474',{waitUntil:'domcontentloaded'});const b=page.getByRole('button',{name:/导\s*出$/});await b.waitFor();await page.waitForFunction(()=>[...document.querySelectorAll('button')].some(b=>b.textContent.replace(/\s/g,'')==='导出'&&!b.disabled));const m=await api('/api/models/95803');assert.equal(m.status,200);assert.equal(m.data.model_code,'大圣Q5F Pro');const specs=Object.fromEntries(m.data.specs.map(s=>[s.spec_name,s.spec_value]));assert.equal(specs['续航方案'],'双锂电池');await page.screenshot({path:path.join(out,'production-task.png'),fullPage:true});return{task:474,model:m.data.model_code,legacyBattery:specs['续航方案']}});
 await check('P02 正式页面重新导出、完成状态和实际Excel五列',async()=>{const response=page.waitForResponse(r=>new URL(r.url()).pathname==='/api/export'&&r.request().method()==='POST');const dl=page.waitForEvent('download',{timeout:90000});await page.getByRole('button',{name:/导\s*出$/}).click();const r=await response;assert.equal(r.status(),200);report.createdExportID=(await r.json()).job_id;save();const f=path.join(out,'任务474_修复后清洗产品.xlsx');await(await dl).saveAs(f);await page.getByText(/正在导出数据/).waitFor({state:'hidden'});const data=workbook(f),sheet=data['智能门锁-已处理'];assert(sheet);assert.equal(sheet.sample.length,1);const row=sheet.sample[0];for(const[k,v]of Object.entries({'续航方式':'双锂电池','人员检测':'支持','人脸识别':'3D','指静脉':'不支持','掌静脉':'不支持'}))assert.equal(row[k],v,k);const job=await api('/api/export/jobs/'+report.createdExportID);assert.equal(job.data.status,'done');assert.equal(job.data.pending_rows,0);assert.equal(job.data.rows,Object.values(data).reduce((n,s)=>n+s.rows,0));await page.screenshot({path:path.join(out,'production-export-done.png'),fullPage:true});fs.writeFileSync(path.join(out,'production-workbook-check.json'),JSON.stringify(data,null,2));return{exportID:report.createdExportID,rows:job.data.rows,pendingRows:0,sample:row,missing:sheet.missing}});
 await check('P03 关联匹配结果页和现有下载格式',async()=>{await page.goto(base+'/match-results?job_id=474');await page.getByRole('button',{name:/下\s*载$/}).waitFor();const dl=page.waitForEvent('download');await page.getByRole('button',{name:/下\s*载$/}).click();const file=path.join(out,'production-reviewed-download.xlsx');await(await dl).saveAs(file);const data=workbook(file);assert.equal(data['匹配结果'].sample[0]['匹配型号'],'大圣Q5F Pro');assert(!data['匹配结果'].headers.includes('续航方式'));await page.screenshot({path:path.join(out,'production-reviewed.png'),fullPage:true});return{rows:data['匹配结果'].rows,existingFormatPreserved:true}});
 await check('P04 上线手册显示、搜索和实际下载一致',async()=>{await page.goto(base+'/manual');await page.getByRole('textbox',{name:'搜索使用手册'}).fill('智能门锁历史属性名称兼容');await page.getByText('智能门锁历史属性名称兼容',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'production-manual.png'),fullPage:true});const dl=page.waitForEvent('download');await page.getByRole('button',{name:'下载完整手册'}).click();const file=path.join(out,'production-manual.md');await(await dl).saveAs(file);assert.equal(fs.readFileSync(file,'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));return{searchMatched:true,downloadEqualsCommittedManual:true}});
 await check('P05 公网静态资源与已验收构建逐文件一致',async()=>{const manifest=JSON.parse(fs.readFileSync(path.join(out,'frontend-manifest.json'))),html=await(await context.request.get(base+'/?verify='+Date.now())).text();const assets=[...html.matchAll(/(?:src|href)="\/(assets\/[^"?]+)"/g)].map(x=>x[1]);assert(assets.length>=5);for(const asset of assets){const r=await context.request.get(base+'/'+asset);assert.equal(r.status(),200);assert.equal(crypto.createHash('sha256').update(await r.body()).digest('hex'),manifest[asset],asset)}return{assets:assets.length}});
 assert.equal(report.exportRequests,1);assert.deepEqual(report.blockedWrites,[]);assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);
})().catch(async e=>{report.failure=e.stack;console.error(e);if(page)await page.screenshot({path:path.join(out,'production-failure.png'),fullPage:true}).catch(()=>{});process.exitCode=1}).finally(async()=>{save();if(browser)await browser.close()});
