const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')
const ts = require('typescript')
const source = fs.readFileSync(require('node:path').join(__dirname, 'index.tsx'), 'utf8')
const ast = ts.createSourceFile('index.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
let handler
const selections = {}
function visit(n) {
  if (ts.isVariableDeclaration(n) && n.name.getText(ast) === 'handleDispute') handler = n.initializer.getText(ast)
  if (ts.isVariableDeclaration(n) && ['handleSelectCandidate', 'handleSelectOtherModel'].includes(n.name.getText(ast))) selections[n.name.getText(ast)] = n.initializer.getText(ast)
  ts.forEachChild(n, visit)
}
visit(ast); assert(handler)
const js = ts.transpileModule('const submit = '+handler, {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText
function harness() {
  const calls=[], errors=[], refreshed=[]; let resolve, reject
  const c={disputeTarget:{id:12,jobId:7},selectedJobId:7,disputeReason:'  配置冲突  ',disputeSavingRef:{current:false},transferNoticeJobRef:{current:7},
    setDisputeError:e=>errors.push(e),setDisputeSaving:()=>{},setDisputeTarget:x=>calls.push(['target',x]),
    confirmMatch:(id,body)=>{calls.push([id,body]);return new Promise((ok,no)=>{resolve=ok;reject=no})},
    message:{success:()=>{}},refreshReviewWorkbench:id=>refreshed.push(id),refreshJobs:()=>{}}
  vm.createContext(c);vm.runInContext(js+'\nthis.submit=submit',c)
  return {c,calls,errors,refreshed,resolve:()=>resolve(),reject:()=>reject(new Error('offline'))}
}
;(async()=>{
  {const h=harness();h.c.disputeReason='   ';const p=h.c.submit();assert.equal(h.calls[0][1].reason,'');h.resolve();await p}
  for (const reason of ['争'.repeat(501)]) {const h=harness();h.c.disputeReason=reason;await h.c.submit();assert.equal(h.calls.length,0);assert(h.errors.at(-1))}
  let h=harness();const pending=h.c.submit();await h.c.submit();assert.equal(h.calls.length,1,'prevent double submits');assert.equal(h.calls[0][0],12);assert.equal(h.calls[0][1].reason,'配置冲突');assert.equal(h.calls[0][1].disputed,true);assert.equal(h.calls[0][1].model_id,undefined,'keep persisted model rather than draft');h.resolve();await pending;assert.deepEqual(h.refreshed,[12]);assert.equal(h.c.disputeSavingRef.current,false)
  h=harness();const failure=h.c.submit();h.reject();await failure;assert.match(h.errors.at(-1),/失败/);assert.deepEqual(h.refreshed,[]);assert.equal(h.c.disputeReason,'  配置冲突  ')
  h=harness();h.c.selectedJobId=8;await h.c.submit();assert.equal(h.calls.length,0,'reject stale modal context')
  h=harness();const stale=h.c.submit();h.c.transferNoticeJobRef.current=8;h.resolve();await stale;assert.deepEqual(h.refreshed,[],'do not refresh new task with old completion')
  assert.match(source,/onOk=\{handleDispute\}/);assert.match(source,/setDisputeTarget\(\{ id: reviewDetail.id, jobId: reviewDetail.clean_job_id/)
  for (const handler of Object.values(selections)) {
    let busy = new Set([13]), release
    const c = {recentModelSelection:{beginSelection:()=>()=>{}},setSelectedModels:()=>{},
      setConfirmingIds:update=>{busy=update(busy)},confirmMatch:()=>new Promise(ok=>{release=ok}),
      message:{success:()=>{}},modelSelectionFeedback:()=>'',refreshReviewWorkbench:async()=>{},refreshReviewDetailInPlace:async()=>{},fetchSummary:()=>{}}
    vm.createContext(c)
    vm.runInContext(ts.transpileModule('const select = '+handler,{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText+'\nthis.select=select',c)
    const saving=c.select(12,99);assert.equal(busy.has(12),true,'dispute entry locked until model save settles')
    release({data:{match_status:'confirmed'}});await saving;assert.equal(busy.has(12),false);assert.equal(busy.has(13),true,'keep other row locks')
    c.confirmMatch=async()=>{throw Error('offline')};await c.select(12,99);assert.equal(busy.has(12),false,'failed model save releases dispute entry')
  }
  console.log('Dispute: trimmed validation, persisted model, double submit, retry, cross-task stale completion passed')
})().catch(e=>{console.error(e);process.exitCode=1})
