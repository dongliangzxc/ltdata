const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const vm = require('node:vm')
const read = file => fs.readFileSync(path.join(__dirname,file),'utf8')
const source = read('index.tsx')
const ast = ts.createSourceFile('index.tsx',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX)
const declarations = {}
function visit(n) {
  if(ts.isVariableDeclaration(n) && n.initializer) declarations[n.name.getText(ast)]=n.initializer.getText(ast)
  ts.forEachChild(n,visit)
}
visit(ast)
function evaluate(code,ctx) {
  const js=ts.transpileModule(code,{compilerOptions:{target:ts.ScriptTarget.ES2020,module:ts.ModuleKind.CommonJS}}).outputText
  vm.runInNewContext(js, ctx)
}
const ctx = {exports:{}, categoryLabelMap:{camera:'摄像头'}, requestId:{current:0}, loadingHistory:{current:false}}
evaluate(read('../../utils/dataPeriod.ts'),ctx)
ctx.formatWeek=ctx.exports.formatWeek
for(const name of ['platformLabelMap','formatPlatform','formatExportScope','loadExportJobs','handleDownload']){
  evaluate('this.'+name+'='+declarations[name],ctx)
}
const scope = {months:[202611,202612],platforms:['JD','tmall','unknown'],category_code:'camera',clean_job_id:469}
assert.equal(ctx.formatExportScope(scope),'202611、202612｜月度｜摄像头｜京东、天猫、unknown')
assert.equal(ctx.formatExportScope({...scope,period_type:'week',weeks:[202701,3],category_name:'监控摄像头'}),'202611、202612｜周度 2027W01、第3周｜监控摄像头｜京东、天猫、unknown')
assert.match(ctx.formatExportScope({...scope,period_type:'week',weeks:[]}),/全部周次/)
assert.equal(ctx.formatExportScope({clean_job_id:469}),'范围未记录')
assert.equal(ctx.formatExportScope({category_code:'retired'}),'月份未记录｜月度｜retired｜平台未记录')
assert.match(source,/title: '下载人'/)
assert.match(source,/清洗任务 #\{row.clean_job_id\}/)
for (const name of ['Match','BrandClean']) {
  const page=read('../'+name+'/index.tsx')
  assert.match(page,/await downloadExport\(job.token, job.filename\)/)
  assert.match(page,/exportPollRef.current !== timer/)
  assert.doesNotMatch(page,/getDownloadUrl/)
}
const tick=()=>new Promise(resolve=>setImmediate(resolve))
;(async()=>{
  const pending=[]
  ctx.listExportJobs=()=>new Promise(resolve=>pending.push(names=>resolve({data:{data:names}})))
  ctx.setExportJobs=items=>{ctx.jobs=items}
  ctx.loadExportJobs()
  ctx.loadExportJobs()
  pending[1](['张三','李四'])
  await tick()
  pending[0]([])
  await tick()
  assert.deepEqual(ctx.jobs,['张三','李四'])
  ctx.downloading=new Set()
  ctx.setDownloading=change=>{ctx.downloading=change(ctx.downloading)}
  ctx.downloadExport=async()=>{throw new Error('拒绝')}
  const job={id:42, token:'abc',filename:'报告.xlsx'}
  await ctx.handleDownload(job)
  assert.equal(ctx.downloading.size,0)
  assert.equal(pending.length,2)
  ctx.downloadExport=async(token,filename)=>{assert.equal(token,'abc');assert.equal(filename,job.filename)}
  await ctx.handleDownload(job)
  assert.equal(pending.length,3)
  assert.equal(ctx.downloading.size,0)
  const manual=JSON.parse(read('../Manual/content.json'))
  const {searchSections}=await import('../Manual/manualTools.mjs')
  assert(searchSections(manual.sections,'下载人').some(s=>s.title.startsWith('数据导出')))
  console.log('Product scope, downloader, request ordering and manual tests passed')
})().catch(e=>{console.error(e);process.exitCode=1})
