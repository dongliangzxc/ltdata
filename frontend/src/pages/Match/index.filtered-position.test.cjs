const assert = require('node:assert/strict')
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), ts = require('typescript')
const compile = s => ts.transpileModule(s, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS } }).outputText
const mod = { exports: {} }
new Function('exports', compile(fs.readFileSync(path.join(__dirname, 'utils/reviewPosition.ts'), 'utf8')))(mod.exports)
const source = fs.readFileSync(process.env.QA_POSITION_SOURCE || path.join(__dirname, 'index.tsx'), 'utf8')
const ast = ts.createSourceFile('index.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
let handler, effect
function visit(n) {
  if (ts.isVariableDeclaration(n) && n.name.getText(ast) === 'handleRecoverFilteredItem') handler = n.initializer.getText(ast)
  if (ts.isCallExpression(n) && n.expression.getText(ast) === 'useEffect' && n.arguments[0]?.getText(ast).includes("activeTab !== 'filtered'") && n.arguments[0]?.getText(ast).includes('setSelectedFilteredId')) effect = n.arguments[0].getText(ast)
  ts.forEachChild(n, visit)
}
visit(ast); assert(handler && effect)
const row = id => ({ id, clean_job_id: 7, item_name: '商品'+id })
const flush = async () => { await Promise.resolve(); await Promise.resolve() }
function harness() {
  const location = { key: 'q:3' }, calls = [], errors = []
  let nav = null, selected = 3, detail = row(3), busy = new Set([99]), page = 1, saveOK, saveNO, listOK, listNO
  const query = JSON.stringify({ jobId:7, keyword:'', searchBy:'item_name', page:1, activeTab:'filtered', sortBy:'default' })
  const c = {filteredActionBusyRef:{current:false},setFilteredActionBusy:()=>{},filteredSelectionScopeRef:{current:'scope'},filteredSelectionScope:'scope',setSelectedFilteredIds:()=>{}, activeTab:'filtered', rerunningRules:false, selectedJobId:7, selectedFilteredId:3, filteredLocation:location, filteredLocationRef:{current:location}, filteredQueryKey:query,
    filteredData:{items:[1,2,3,4].map(row),total:4,filteredQueryKey:query}, transferNoticeJobRef:{current:7},
    recoverFilteredItem:id=>{calls.push(['recover',id]);return new Promise((yes,no)=>{saveOK=yes;saveNO=no})},
    refreshFilteredAsync:()=>{calls.push(['list']);return new Promise((yes,no)=>{listOK=yes;listNO=no})},
    refreshFiltered:()=>calls.push(['refresh-current']),refreshJobs:()=>calls.push(['jobs']),refreshPending:()=>calls.push(['pending']),fetchSummary:()=>calls.push(['summary']),
    setRecoveringFilteredIds:f=>{busy=f(busy)},setFilteredNavigation:value=>{nav=typeof value==='function'?value(nav):value},
    setSelectedFilteredId:value=>{selected=value},setFilteredDetail:value=>{detail=value},setPage:value=>{page=value},
    message:{success:()=>{},error:e=>errors.push(e)},page:1,nextReviewPosition:mod.exports.nextReviewPosition }
  vm.createContext(c);vm.runInContext(compile('const submit='+handler+';const reconcile='+effect)+'\nthis.submit=submit;this.reconcile=reconcile',c)
  return { c,calls,errors,save:()=>saveOK({data:{recovered:1}}),failSave:()=>saveNO(Error('403')),list:data=>listOK(data),failList:()=>listNO(Error('offline')),
    get nav(){return nav},get selected(){return selected},get detail(){return detail},get page(){return page},get busy(){return busy},
    reconcile(data,navigation=nav){c.filteredData=data;c.filteredNavigation=navigation;c.reconcile()} }
}
async function main() {
  let h = harness(), saving = h.c.submit(row(3)); assert(h.busy.has(3)); assert(h.busy.has(99)); assert.equal(h.nav,null)
  h.save();await saving;assert.equal(h.nav.itemId,3);assert.equal(h.busy.has(3),false,'cancelled list reload must not keep recovery locked');assert(h.busy.has(99),'preserve other row locks')
  const data={items:[1,2,4].map(row),total:3,filteredQueryKey:h.c.filteredQueryKey}
  h.reconcile(data);assert.equal(h.selected,3,'no first-row fallback while refresh pending')
  h.list(data);await flush();h.reconcile(data);assert.equal(h.selected,4,'actual save+effect continues to successor');assert.equal(h.detail.id,4,'list selection and detail agree')
  h=harness();saving=h.c.submit(row(3));h.failSave();await saving;assert.equal(h.nav,null);assert.equal(h.selected,3);assert.equal(h.calls.length,1);assert(!h.busy.has(3),'failure unlocks retry')
  h=harness();saving=h.c.submit(row(3));h.save();await saving;h.failList();await flush();assert.equal(h.nav,null);assert.equal(h.selected,3);assert.match(h.errors[0],/已恢复.*刷新失败/)
  for(const key of ['q:4','other-filter:3','other-page:3','q:3']) {
    h=harness();saving=h.c.submit(row(3));h.c.filteredLocationRef.current={key};h.save();await saving;assert.equal(h.nav,null,'manual navigation, including away-and-back, wins');assert(h.calls.some(c=>c[0]==='refresh-current'))
  }
  h=harness();saving=h.c.submit(row(3));h.c.transferNoticeJobRef.current=8;h.save();await saving;assert.deepEqual(h.calls,[['recover',3],['jobs']],'old task completion only refreshes the global task list')
  h=harness();saving=h.c.submit(row(3));h.save();await saving;h.c.filteredLocationRef.current={key:'q:4'};h.list(data);await flush();assert.equal(h.nav.result,undefined,'late list completion never overrides chosen row')
  for(const change of [c=>c.activeTab='pending',c=>c.selectedJobId=8,c=>c.selectedFilteredId=4,c=>c.filteredData.filteredQueryKey='old',c=>c.filteredLocationRef.current={key:'q:3'}]) {h=harness();change(h.c);await h.c.submit(row(3));assert.equal(h.calls.length,0,'reject stale confirmation before POST')}
  // Execute the real filtered selection effect across boundaries and scopes.
  for(const [before,id,after,total,page,expected] of [
    [[1,2,3,4],3,[1,2,4],3,1,4],[[9,6,3,1],6,[9,3,1],3,1,3],
    [[1,2,3],3,[1,2,4],3,1,4],[[1,2,3],3,[1,2],2,1,2],[[1],1,[],0,1,null]
  ]) {h=harness();const d={items:after.map(row),total,filteredQueryKey:h.c.filteredQueryKey};const n={queryKey:h.c.filteredQueryKey,location:h.c.filteredLocation,before,itemId:id,result:d};h.c.page=page;h.reconcile(d,n);assert.equal(h.selected,expected);assert.equal(h.detail?.id??null,expected)}
  h=harness();h.reconcile({items:[row(21)],total:1,filteredQueryKey:'other-task'});assert.equal(h.selected,3,'stale task/page data ignored')
  h=harness();const empty={items:[],total:20,filteredQueryKey:h.c.filteredQueryKey};h.c.page=2;h.reconcile(empty,{queryKey:h.c.filteredQueryKey,location:h.c.filteredLocation,before:[21],itemId:21,result:empty});assert.equal(h.page,1);assert.equal(h.nav.edge,'last');assert.equal(JSON.parse(h.nav.queryKey).page,1)
  assert.match(source,/data-filtered-id=\{item.id\}/)
  console.log('Filtered position: actual recovery/effect, order, boundaries, failure, refresh failure, permissions/stale entry, manual override, task isolation and lock release passed')
}
main().catch(e=>{console.error(e);process.exitCode=1})
