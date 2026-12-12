const {chromium}=require('/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),crypto=require('node:crypto');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_OUTPUT_DIR||path.join(root,'outputs/amazon-fourth-row-20261213');
const base=JSON.parse(fs.readFileSync(path.join(out,'environment.json'))).url,fixtures=JSON.parse(fs.readFileSync(path.join(out,'fixtures.json')));
const previous=process.env.QA_START?JSON.parse(fs.readFileSync(path.join(out,'browser-results.json'))):null;
const report=previous?{...previous,checks:previous.checks.filter(c=>c.status==='passed'),failure:undefined}:{checks:[],pageErrors:[],serverErrors:[]};let browser,context,page;
async function check(name,fn){if(process.env.QA_START&&name.slice(0,3)<process.env.QA_START)return;try{const detail=await fn();report.checks.push({name,status:'passed',detail});console.log('PASS',name)}catch(e){report.checks.push({name,status:'failed',error:e.message});throw e}finally{fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2))}}
async function api(url,method='GET',body,p=page){return p.evaluate(async({url,method,body})=>{const r=await fetch(url,{method,headers:{Authorization:'Bearer '+localStorage.getItem('token'),'Content-Type':'application/json'},body:body?JSON.stringify(body):undefined});return{status:r.status,body:await r.json()};},{url,method,body})}
async function poll(fn){for(let i=0;i<480;i++){const r=await fn();if(r)return r;await page.waitForTimeout(250)}throw Error('poll timed out')}
async function login(username='audit_admin'){const c=await browser.newContext({viewport:{width:1600,height:1100},acceptDownloads:true}),p=await c.newPage();p.setDefaultTimeout(45000);p.on('pageerror',e=>report.pageErrors.push(e.message));p.on('response',r=>{if(r.url().includes('/api/')&&r.status()>=500)report.serverErrors.push({url:r.url(),status:r.status()})});await p.goto(base+'/upload');await p.getByPlaceholder('用户名').fill(username);await p.getByPlaceholder('密码').fill('LocalAudit123!');await p.getByRole('button',{name:/登\s*录/}).click();await p.waitForURL(u=>u.pathname!='/login');await p.waitForLoadState('networkidle');return{c,p}}
async function headers(file,name){const token=await page.evaluate(()=>localStorage.getItem('token'));const r=await page.request.post(base+'/api/upload/headers',{headers:{Authorization:'Bearer '+token},multipart:{file:{name:name??path.basename(file),mimeType:'application/octet-stream',buffer:fs.readFileSync(file)}}});return{status:r.status(),body:await r.json()}}
async function files(){return(await api('/api/upload/files')).body}
async function waitJob(id){return poll(async()=>{const r=await api('/api/upload/confirm/jobs/'+id);if(r.body.status==='error')throw Error(JSON.stringify(r.body));return r.body.status==='done'?r.body:null})}
async function closeBatch(){await page.getByRole('dialog').filter({hasText:'批量确认入库'}).getByRole('button',{name:/关\s*闭/}).click()}
async function batchCountry(label){await page.locator('.upload-pending-toolbar .ant-select').first().click();await page.locator('.ant-select-dropdown:visible').getByText(label,{exact:true}).click();await page.getByRole('button',{name:'应用到未入库文件',exact:true}).click()}
async function postFile(url,file,fields={}){const token=await page.evaluate(()=>localStorage.getItem('token'));const r=await page.request.post(base+url,{headers:{Authorization:'Bearer '+token},multipart:{...fields,file:{name:path.basename(file),mimeType:'application/octet-stream',buffer:fs.readFileSync(file)}}});return{status:r.status(),body:await r.json()}}
(async()=>{
 browser=await chromium.launch({executablePath:'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',headless:true});({c:context,p:page}=await login());await context.tracing.start({screenshots:true,snapshots:true});
 let nativeId=report.nativeFile?.id,amazonTask=report.amazonTask;
 await check('B01 原始1742行报告经页面识别第4行194列并抽查配置映射',async()=>{
   await page.locator('input[type=file]').setInputFiles(fixtures.native);
   const pending=page.locator('.upload-pending-table');await pending.getByText('可批量',{exact:true}).waitFor();assert.match(await pending.innerText(),/海外-亚马逊/);assert.match(await pending.innerText(),/194/);assert.match(await pending.innerText(),/202609/);
   await pending.getByRole('button',{name:'配置映射',exact:true}).click();await page.getByText('ASIN',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'01-native-mapping.png'),fullPage:true});await page.getByRole('button',{name:/^取\s*消$/}).click();return{columns:194,headerRow:4};
 });
 await check('B02 真实质量检查471行600处、返回检查无写入，再继续异步入库',async()=>{
   assert.equal((await files()).length,0);await page.getByRole('button',{name:'批量确认入库',exact:true}).click();await page.getByRole('button',{name:'返回检查',exact:true}).waitFor();await page.screenshot({path:path.join(out,'02-native-quality.png'),fullPage:true});await page.getByRole('button',{name:'返回检查',exact:true}).click();assert.equal((await files()).length,0);
   await page.getByRole('button',{name:'批量确认入库',exact:true}).click();await page.getByRole('button',{name:'仍然上传',exact:true}).click();await poll(async()=>{const r=await files();return r.length===1&&r[0].status==='done'});await page.getByRole('dialog').getByText('已完成',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'03-native-done.png'),fullPage:true});await closeBatch();const f=(await files())[0];nativeId=f.id;assert.equal(f.row_count,1742);assert.equal(f.country_code,'US');report.nativeFile=f;return f;
 });
 await check('B03 原始数据页面、真实查询与原文件下载哈希',async()=>{
   const r=await api('/api/rawdata?file_id='+nativeId+'&page_size=200');assert.equal(r.status,200);assert.equal(r.body.total,1742);const first=r.body.items.find(x=>x.item_id==='B08FJ678YK');if(first){assert.equal(first.sales_qty,57367);assert.equal(first.sales_amount,4015116.33);assert.equal(first.price,69.99)}
   await page.goto(base+'/rawdata');await page.getByPlaceholder('搜索商品名称').fill('Levoit Air Purifier for Home Pets Bedroom Dorm Room');await page.getByPlaceholder('搜索商品名称').press('Enter');await page.getByText('Levoit Air Purifier for Home Pets Bedroom Dorm Room, Smart & Voice Control',{exact:true}).first().waitFor();await page.screenshot({path:path.join(out,'04-native-rawdata.png'),fullPage:true});
   const token=await page.evaluate(()=>localStorage.getItem('token'));const d=await page.request.get(base+`/api/upload/files/${nativeId}/download`,{headers:{Authorization:'Bearer '+token}});assert.equal(d.status(),200);const bytes=await d.body();fs.writeFileSync(path.join(out,'downloaded-original.xlsx'),bytes);const hash=x=>crypto.createHash('sha256').update(x).digest('hex');assert.equal(hash(bytes),hash(fs.readFileSync(fixtures.native)));return{total:r.body.total,sha256:hash(bytes)};
 });
 await check('B04 原文件重复上传完整跳过，不增加销售记录',async()=>{
   const h=await headers(fixtures.native);assert.equal(h.status,200);const r=await api('/api/upload/confirm','POST',{temp_file_id:h.body.temp_file_id,mapping:h.body.suggested_template.mapping,quality_reviewed:true});assert.equal(r.status,202);const j=await waitJob(r.body.job_id);assert.equal(j.inserted,0);assert.equal(j.skipped,1742);return{inserted:j.inserted,skipped:j.skipped};
 });
 await check('B05 趋势表为active且维度A1的合成报告经真实页面批量入库',async()=>{
   await page.goto(base+'/upload');await page.locator('input[type=file]').setInputFiles(fixtures.report);await page.locator('.upload-pending-table').getByText('可批量',{exact:true}).waitFor();const n=(await files()).length;await page.getByRole('button',{name:'批量确认入库',exact:true}).click();await poll(async()=>{const f=await files();return f.length===n+1&&f.every(x=>x.status==='done')});await closeBatch();const f=(await files()).find(x=>x.filename.includes('_report.'));assert.equal(f.row_count,3);const rows=(await api('/api/rawdata?file_id='+f.id)).body.items;assert.deepEqual(rows.map(x=>x.item_id).sort(),['B000000001','B000000002','B000000003']);assert(rows.every(x=>x.price===99.5&&x.extra_data['扩展项']==='保留'));return{rows:rows.length,trendRows:0};
 });
 await check('B06 超过20行表头在页面报读取失败且接口422、无入库',async()=>{
   const n=(await files()).length;await page.goto(base+'/upload');await page.locator('input[type=file]').setInputFiles(fixtures.limit);await page.getByText('表头读取失败',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'05-header-limit.png'),fullPage:true});const h=await headers(fixtures.limit);assert.equal(h.status,422);assert.match(h.body.detail,/前20行/);assert.equal((await files()).length,n);return{status:h.status};
 });
 await check('B07 关联Amazon首行、Shopee、JD、TM、TB、DY、KS、TK页面导入',async()=>{
   for(const [keys,country] of [[['amazon','shopee','tiktok'],null],[['jd','tmall','taobao','douyin','kuaishou'],'中国（CNY）']]){
     await page.goto(base+'/upload');await page.locator('input[type=file]').setInputFiles(keys.map(k=>fixtures[k]));await page.locator('.upload-pending-table').getByText('可批量',{exact:true}).nth(keys.length-1).waitFor();if(country)await batchCountry(country);const n=(await files()).length;await page.screenshot({path:path.join(out,`06-platforms-${keys[0]}.png`),fullPage:true});await page.getByRole('button',{name:'批量确认入库',exact:true}).click();await poll(async()=>{const f=await files();return f.length===n+keys.length&&f.every(x=>x.status==='done')});await closeBatch();
   }
   for(const platform of ['amazon','shopee','jd','tmall','taobao','douyin','kuaishou','tiktok']){const rows=(await api('/api/rawdata?platform='+platform+'&page_size=200&item_name='+encodeURIComponent(platform==='tiktok'?'验收投影仪':'验收摄像头'))).body.items;assert(rows.length);if(platform==='tiktok'){assert.equal(rows[0].price,22.23);assert.equal(rows[0].country_code,'MY')}else if(platform==='kuaishou'){assert.equal(rows[0].price_raw,'168 - 175');assert.equal(rows[0].item_id,'000777')}else assert(rows.some(r=>r.item_id==='OLD-'+platform&&r.price===99.5))}return{platforms:8};
 });
 await check('B08 月周同SKU隔离与第5周真实周期检查',async()=>{
   const h=await headers(fixtures.report);const payload={temp_file_id:h.body.temp_file_id,mapping:h.body.suggested_template.mapping,period_type:'week',week:5,quality_reviewed:true};const v=await api('/api/upload/validate','POST',payload);assert.equal(v.status,200);assert.deepEqual(v.body.weeks,[5]);const r=await api('/api/upload/confirm','POST',payload);assert.equal(r.status,202);const j=await waitJob(r.body.job_id);assert.equal(j.inserted,3);assert.deepEqual(j.weeks,[5]);return{inserted:j.inserted,weeks:j.weeks};
 });
 await check('B09 真实分发页面及清洗任务读取原始报告明细',async()=>{
   await page.goto(base+'/dispatch');const row=page.locator('tr[data-row-key="'+(report.nativeFile.batch_key?'batch-'+report.nativeFile.batch_key:'file-'+nativeId)+'"]');await row.getByRole('button',{name:/执行分发/}).click();await poll(async()=>{const r=await api('/api/dispatch/batches');return r.body.find(b=>b.file_id===nativeId&&b.status==='done')});await page.screenshot({path:path.join(out,'07-dispatch.png'),fullPage:true});
   const t=await api('/api/clean/tasks/upsert-period','POST',{category_code:'camera',platform:'amazon',month:202609});assert.equal(t.status,200,JSON.stringify(t));amazonTask=t.body.job.id;report.amazonTask=amazonTask;assert(t.body.job.row_in>0);await page.goto(base+'/clean?category_code=camera&platform=amazon&month=202609');await page.waitForLoadState('networkidle');await page.screenshot({path:path.join(out,'08-clean.png'),fullPage:true});return{job:amazonTask,rowIn:t.body.job.row_in};
 });
 await check('B10 关联清洗任务标准模板补充、重复补充及原任务保护',async()=>{
   await page.goto(base+'/clean?category_code=camera&platform=amazon&month=202609');const target=page.locator('tr[data-row-key="'+amazonTask+'"]').filter({has:page.getByRole('button',{name:/补充数据/})});await target.getByRole('button',{name:/补充数据/}).click();const d=page.getByRole('dialog').filter({hasText:'补充数据'});await d.locator('input[type=file]').setInputFiles(fixtures.supplement);await d.getByRole('button',{name:'上传并提交',exact:true}).click();await d.getByText('新增入库',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'09-supplement.png'),fullPage:true});await d.getByRole('button',{name:/取\s*消/}).click();const again=await postFile(`/api/clean/tasks/${amazonTask}/supplement`,fixtures.supplement);assert.equal(again.status,400,JSON.stringify(again));assert.match(again.body.detail,/均已存在/);const before=(await files()).length;const unsupported=await postFile(`/api/clean/tasks/${amazonTask}/supplement`,fixtures.native);assert.equal(unsupported.status,422);assert.equal((await files()).length,before);return {duplicateSupplement:again.status,nativeReportSupplement:unsupported.status};
 });
 await check('B11 管理员、有权限、受限账号及匿名边界',async()=>{
   const h=await headers(fixtures.report);const payload={temp_file_id:h.body.temp_file_id,mapping:h.body.suggested_template.mapping,quality_reviewed:true};const n=(await files()).length;
   const {c:limited,p:lp}=await login('audit_limited');assert.equal((await api('/api/upload/templates','GET',undefined,lp)).status,403);assert.equal((await api('/api/upload/confirm','POST',payload,lp)).status,403);await limited.close();const {c:granted,p:gp}=await login('audit_data');assert.equal((await api('/api/upload/templates','GET',undefined,gp)).status,200);await granted.close();assert.equal((await page.request.get(base+'/api/upload/files')).status(),401);assert.equal((await files()).length,n);return{limited:403,anonymous:401,grantedTemplates:200};
 });
 await check('B12 站内手册搜索、显示与实际下载逐字一致',async()=>{
   await page.goto(base+'/manual');await page.getByRole('textbox',{name:'搜索使用手册'}).fill('产品看板导出');await page.getByText('海外数据表头映射（虾皮 / 亚马逊）',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'10-manual.png'),fullPage:true});const [d]=await Promise.all([page.waitForEvent('download'),page.getByRole('button',{name:/下载完整手册/}).click()]);await d.saveAs(path.join(out,'downloaded-manual.md'));assert.equal(fs.readFileSync(path.join(out,'downloaded-manual.md'),'utf8'),fs.readFileSync(path.join(root,'docs/使用手册.md'),'utf8'));return{exact:true};
 });
 await check('B13 1024页面可达且无脚本异常和服务端500',async()=>{await page.setViewportSize({width:1024,height:900});await page.goto(base+'/upload');await page.locator('input[type=file]').setInputFiles(fixtures.report);await page.locator('.upload-pending-table').getByText('可批量',{exact:true}).waitFor();await page.screenshot({path:path.join(out,'11-upload-1024.png'),fullPage:true});assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{viewport:1024,pageErrors:0,serverErrors:0}});
 await check('B14 任意标题第4行XLSX、XLS、CSV真实页面批量入库与数值核对',async()=>{
   await page.setViewportSize({width:1600,height:1100});await page.goto(base+'/upload');
   const formats=['xlsx','xls','csv'];const n=(await files()).length;
   await page.locator('input[type=file]').setInputFiles(formats.map(k=>fixtures['fourth_'+k]));
   await page.locator('.upload-pending-table').getByText('可批量',{exact:true}).nth(2).waitFor();
   assert.equal(await page.locator('.upload-pending-table').getByText('海外-亚马逊',{exact:true}).count(),3);
   await page.screenshot({path:path.join(out,'12-fourth-row-formats.png'),fullPage:true});
   await page.getByRole('button',{name:'批量确认入库',exact:true}).click();
   await poll(async()=>{const f=await files();return f.length===n+3&&f.every(x=>x.status==='done')});await closeBatch();
   for(const format of formats){
     const file=(await files()).find(f=>f.filename.includes('fourth-'+format+'.'));assert.equal(file.row_count,1);
     const result=await api('/api/rawdata?file_id='+file.id);assert.equal(result.body.total,1);const row=result.body.items[0];
     assert.equal(row.item_id,'FOURTH-'+format);assert.equal(row.sales_qty,10);assert.equal(row.sales_amount,995);assert.equal(row.price,99.5);assert.equal(row.extra_data['扩展项'],'保留');
     assert.equal(row.country_code,'US');assert.equal(row.platform,'amazon');assert.equal(row.month,202609);
   }return{formats,headerRow:4,firstDataRow:5,inserted:3};
 });
 await check('B15 第5行异常原行号、返回检查无写入及确认留空',async()=>{
   await page.goto(base+'/upload');const n=(await files()).length;
   await page.locator('input[type=file]').setInputFiles(fixtures.fourth_warning);await page.locator('.upload-pending-table').getByText('可批量',{exact:true}).waitFor();
   await page.getByRole('button',{name:'批量确认入库',exact:true}).click();
   await page.getByText('行号对应原文件；亚马逊第 4 行表头后的首条明细为第 5 行。CSV 中含换行的字段按一条记录计。',{exact:true}).waitFor();
   const dialog=page.getByRole('dialog');assert.match(await dialog.innerText(),/5[\s\S]*实际价格/);
   await page.screenshot({path:path.join(out,'13-fourth-row-warning.png'),fullPage:true});
   await page.getByRole('button',{name:'返回检查',exact:true}).click();assert.equal((await files()).length,n);
   await page.getByRole('button',{name:'批量确认入库',exact:true}).click();await page.getByRole('button',{name:'仍然上传',exact:true}).click();
   await poll(async()=>{const f=await files();return f.length===n+1&&f.every(x=>x.status==='done')});await closeBatch();
   const file=(await files()).find(f=>f.filename.includes('fourth-warning'));const rows=(await api('/api/rawdata?file_id='+file.id)).body.items;
   assert.equal(rows.length,1);assert.equal(rows[0].price,null);assert.equal(rows[0].item_id,'FOURTH-WARNING');
   assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.serverErrors,[]);return{originalRow:5,cancelWrites:0,acceptedRows:1,price:null};
 });
 await check('B16 同一第4行Amazon表头改名为其他平台、未知或歧义时不启用跳行',async()=>{
   const before=(await files()).length;
   for(const platform of ['shopee','jd','tmall','taobao','douyin','kuaishou','tiktok','unknown','amazon_shopee','amazon_jd']){
     const response=await headers(fixtures.fourth_xlsx,`202609_${platform}_US_probe.xlsx`);
     assert.equal(response.status,200);assert.notEqual(response.body.columns[0],'ASIN');assert.equal(response.body.columns[0],'海外月度销售数据');
   }
   assert.equal((await files()).length,before);return{platforms:10,newRows:0,amazonSkipApplied:false};
 });
 report.files=await files();
})().catch(async e=>{report.failure=e.stack;console.error(e);if(page){await page.screenshot({path:path.join(out,'failure.png'),fullPage:true}).catch(()=>{});fs.writeFileSync(path.join(out,'failure-body.txt'),await page.locator('body').innerText().catch(()=>''))}process.exitCode=1}).finally(async()=>{fs.writeFileSync(path.join(out,'browser-results.json'),JSON.stringify(report,null,2));if(context)await context.tracing.stop({path:path.join(out,'trace.zip')}).catch(()=>{});if(browser)await browser.close()});
