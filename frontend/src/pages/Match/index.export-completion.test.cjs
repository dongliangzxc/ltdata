const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript')
const src=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8')
const ast=ts.createSourceFile('index.tsx',src,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX)
let expression,handler,button
const setup=[]
function visit(n){
 if(ts.isVariableDeclaration(n)&&['taskMonths','canExportPendingAttrs'].includes(n.name.getText(ast)))setup.push('const '+n.getText(ast))
 if(ts.isVariableDeclaration(n)&&n.name.getText(ast)==='exportBlockedReason')expression=n.initializer.getText(ast)
 if(ts.isVariableDeclaration(n)&&n.name.getText(ast)==='handleExport')handler=n.initializer.getText(ast)
 if(ts.isJsxOpeningElement(n)&&n.tagName.getText(ast)==='Button'&&n.getText(ast).includes('onClick={handleExport}'))button=n.getText(ast)
 ts.forEachChild(n,visit)
}visit(ast)
const helpers={};vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(__dirname,'../../utils/modelReview.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,{exports:helpers})
const monthly={status:'reviewing',week_of_month:0,source_scope:{months:[202611]}}
const reason=(summary,selectedJob=monthly)=>vm.runInNewContext([...setup,expression].join(';'),{summary,selectedJobId:1,selectedJob,...helpers})
const complete={clean_job_id:1,pending:0,text_only:0,attrs_pending:0,disputed:0,model_pending:0,invalid_model:0}
assert(reason(null));assert(reason({...complete,clean_job_id:2}));assert.equal(reason(complete),'')
const attrs={...complete,attrs_pending:18}
assert.equal(reason(attrs),'')
assert.equal(helpers.reviewTodoCount(attrs),18)
assert.equal(reason(attrs,{status:'published'}),'')
assert(reason(attrs,null))
assert(reason({...attrs,clean_job_id:2}))
for(const job of [{...monthly,week_of_month:202647},{...monthly,source_scope:{months:[202611,202612]}}]){
 assert.match(reason(attrs,job),/待补属性/)
 assert.equal(reason(complete,job),'')
}
for(const status of ['processing','failed','queued'])assert(reason(attrs,{...monthly,status}))
for(const key of ['pending','text_only','disputed','model_pending','invalid_model']){
 const message=reason({...attrs,[key]:1})
 assert(message,key)
 assert.doesNotMatch(message,/待补属性/)
}
assert(src.includes('可导出本月数据'))
assert.equal(reason({...complete,excluded:99,ignored:99,matched:1,confirmed:1,ai_confirmed:1}),'')
assert(button.includes('!!exportBlockedReason'));assert(src.includes('message={exportBlockedReason}'))
;(async()=>{
 let called=0,warnings=[]
 const c={exportPollRef:{current:null},selectedJobId:1,exportBlockedReason:'请先完成整个任务',message:{warning:x=>warnings.push(x)},triggerExport:()=>{called++}}
 vm.createContext(c);vm.runInContext(ts.transpileModule('const run='+handler,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText+';this.run=run',c)
 await c.run();assert.equal(called,0);assert.equal(warnings.length,1)
 assert(src.includes('summary.clean_job_id !== selectedJobId'));assert(!expression.includes('summaryView'))
 console.log('export completion task-wide readiness, state boundaries and handler guard passed')
})().catch(e=>{console.error(e);process.exitCode=1})
