const assert = require('node:assert/strict')
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), ts = require('typescript')
const compile = s => ts.transpileModule(s, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS } }).outputText
const mod = { exports: {} }
new Function('exports', compile(fs.readFileSync(path.join(__dirname, 'utils/reviewPosition.ts'), 'utf8')))(mod.exports)
const next = (...args) => JSON.parse(JSON.stringify(mod.exports.nextReviewPosition(...args)))
assert.deepEqual(next([1,2,3,4],3,[1,2,4],3,1),{id:4,page:1},'middle removal continues down')
assert.deepEqual(next([1,2,3,4],3,[1,2,3,4],4,1),{id:4,page:1},'retained confirmed row also continues down')
assert.deepEqual(next([9,6,3,1],6,[9,3,1],3,1),{id:3,page:1},'display order rather than numeric IDs')
assert.deepEqual(next([1,2,3],2,[1,4],2,1),{id:4,page:1},'multiple removed rows use filled slot')
assert.deepEqual(next([1,2,3],2,[4,5],2,1),{id:4,page:1},'same-title removal of preceding rows still selects pulled-in successor')
const ids=Array.from({length:20},(_,i)=>i+1)
assert.deepEqual(next(ids,20,[...ids.slice(0,19),21],30,1),{id:21,page:1},'page-tail removal uses row pulled in from next page')
assert.deepEqual(next(ids,20,ids,30,1),{id:null,page:2,edge:'first'},'page-tail retained row goes forward one page')
assert.deepEqual(next([21],21,[],20,2),{id:null,page:1,edge:'last'},'empty final page returns to preceding page tail')
assert.deepEqual(next([1,2,3],3,[1,2],2,1),{id:2,page:1},'queue end stays near tail')
assert.deepEqual(next([1],1,[],0,1),{id:null,page:1},'last item clears detail')
assert.deepEqual(next([1],1,[1],1,1),{id:1,page:1},'single retained item stays visible')
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8')
const ast=ts.createSourceFile('index.tsx',source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX),handlers={};let reconcile, autoTab
function visit(n){
 if(ts.isVariableDeclaration(n)&&['refreshReviewWorkbench','handleSelectOtherModel','handleSelectCandidate'].includes(n.name.getText(ast)))handlers[n.name.getText(ast)]=n.initializer.getText(ast)
 if(ts.isCallExpression(n)&&n.expression.getText(ast)==='useEffect'&&n.arguments[0]?.getText(ast).includes('nextReviewPosition(')&&n.arguments[0]?.getText(ast).includes('pendingData'))reconcile=n.arguments[0].getText(ast)
 if(ts.isCallExpression(n)&&n.expression.getText(ast)==='useEffect'&&n.arguments[0]?.getText(ast).includes('const counts: Record<ReviewTabKey'))autoTab=n.arguments[0].getText(ast)
 ts.forEachChild(n,visit)
}
visit(ast);assert(reconcile)
async function main(){
 for(const name of ['handleSelectOtherModel','handleSelectCandidate']){
  const events=[];let fail=false
  const c={recentModelSelection:{beginSelection:()=>()=>{}},setConfirmingIds:f=>f(new Set()),setSelectedModels:()=>{},confirmMatch:async()=>{if(fail)throw Error('422');return{data:{match_status:'confirmed'}}},message:{success:()=>{}},modelSelectionFeedback:()=>'',refreshReviewWorkbench:async id=>events.push(id)}
  vm.createContext(c);vm.runInContext(compile('const run='+handlers[name])+'\nthis.run=run',c)
  await c.run(3,10);assert.deepEqual(events,[3],name+' advances once on success');events.length=0;fail=true;await c.run(3,10);assert.deepEqual(events,[],name+' does not advance on failure')
 }
 let release,nav=null,refreshes=0,selected=3,detail='old',page=1,errors=[]
 const c={completedReviewQueueRef:{current:null},reviewQueueKey:'task:pending',reviewLocationRef:{current:'queue:3'},reviewLocationKey:'queue:3',reviewQueryKey:'[1,"",1,1]',selectedReviewId:3,pendingData:{items:[{id:1},{id:2},{id:3},{id:4}]},
 setReviewNavigation:v=>{nav=typeof v==='function'?v(nav):v},fetchSummary:()=>{},refreshPendingAsync:()=>{refreshes++;return new Promise(ok=>{release=ok})},message:{error:e=>errors.push(e)}}
 vm.createContext(c);vm.runInContext(compile('const run='+handlers.refreshReviewWorkbench)+'\nthis.run=run',c)
 let running=c.run(3);assert.equal(nav.matchId,3);const result={items:[{id:1},{id:2},{id:4}],total:3,reviewQueryKey:c.reviewQueryKey};release(result);await running;assert.equal(nav.result,result)
 const e={...c,rerunningRules:false,activeTab:'pending',page:1,reviewNavigation:nav,pendingData:result,nextReviewPosition:mod.exports.nextReviewPosition,setSelectedReviewId:id=>{selected=id},setReviewDetail:v=>{detail=v},setPage:p=>{page=p}}
 vm.createContext(e);vm.runInContext(compile('const effect='+reconcile)+'\nthis.effect=effect',e);e.effect();assert.equal(selected,4,'actual selection effect keeps successor, not first')
 e.pendingData={...result,reviewQueryKey:'other task'};selected=8;e.effect();assert.equal(selected,8,'old task/page data ignored')
 e.pendingData=result;e.reviewNavigation={...nav,locationKey:'queue:2'};e.effect();assert.equal(selected,8,'manual selection cancels pending navigation')
 c.reviewLocationRef.current='other task';await c.run(3);assert.equal(refreshes,1,'late save cannot refresh another task')
 c.reviewLocationRef.current='queue:3';running=c.run(3);c.reviewLocationRef.current='queue:4';release(result);await running;assert.equal(nav.result,undefined,'manual move during list fetch ignores completion')
 c.reviewLocationRef.current='queue:3';c.refreshPendingAsync=async()=>{throw Error('offline')};await c.run(3);assert.equal(nav,null,'failed refresh releases navigation lock');assert.match(errors[0],/刷新失败/)
 e.pendingData=result;e.reviewNavigation={queryKey:e.reviewQueryKey,locationKey:e.reviewLocationKey,before:[1,2,3,4],matchId:3};selected=3;e.effect();assert.equal(selected,3,'while refresh is pending, never fall back to first')
 assert.equal(detail,'old');assert.equal(page,1)
 const t={summary:{confirmed:1},rerunningRules:false,activeTab:'pending',filteredData:null,completedReviewQueueRef:{current:'task:pending'},reviewQueueKey:'task:pending',setActiveTab:()=>{throw Error('finished queue must not auto-switch tabs')}};vm.createContext(t);vm.runInContext(compile('const effect='+autoTab)+'\nthis.effect=effect',t);t.effect()
 console.log('Review position: order, retain/remove, pagination, empty/end, failure, real callbacks/effect and stale-context isolation passed')
}
main().catch(e=>{console.error(e);process.exitCode=1})
