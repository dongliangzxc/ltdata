const assert = require('node:assert/strict'), fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), ts = require('typescript');
const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8');
const handler = source.slice(source.indexOf('  const handleRecoverFilteredItem ='), source.indexOf('  const handlePublish ='));
function setup() {
  const s={loading:new Set(),selected:1,detail:{id:1},calls:[],jobRef:{current:7},locationRef:{current:'initial'}};
  let resolve, reject; const response=new Promise((a,b)=>{resolve=a;reject=b});
  const env={recoverFilteredItem:id=>{s.calls.push(['recover',id]);return response},message:{success:x=>s.calls.push(['success',x])},
    transferNoticeJobRef:s.jobRef,reviewLocationRef:s.locationRef,reviewLocationKey:'initial',
    setRecoveringFilteredIds:f=>s.loading=f(s.loading),setSelectedFilteredId:f=>s.selected=f(s.selected),setFilteredDetail:f=>s.detail=f(s.detail),
    refreshJobs:()=>s.calls.push(['jobs']),refreshFiltered:()=>s.calls.push(['filtered']),refreshPending:()=>s.calls.push(['pending']),fetchSummary:()=>s.calls.push(['summary'])};
  vm.runInNewContext(ts.transpileModule(handler+'\nglobalThis.handle=handleRecoverFilteredItem;', {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,env);
  return{s,run:()=>env.handle({id:1,clean_job_id:7}),resolve,reject};
}
(async()=>{
 let t=setup(),p=t.run();assert.ok(t.s.loading.has(1));t.resolve({});await p;
 assert.equal(t.s.selected,null);assert.equal(t.s.detail,null);assert.equal(t.s.loading.size,0);
 assert.deepEqual(t.s.calls.filter(x=>x[0]!=='success').map(x=>x[0]),['recover','jobs','filtered','pending','summary']);
 t=setup();p=t.run();t.s.jobRef.current=8;t.s.selected=2;t.s.detail={id:2};t.resolve({});await p;
 assert.equal(t.s.selected,2);assert.equal(t.s.detail.id,2);assert.deepEqual(t.s.calls.filter(x=>x[0]!=='success').map(x=>x[0]),['recover','jobs']);
 t=setup();p=t.run();t.s.selected=2;t.s.detail={id:2};t.resolve({});await p;
 assert.equal(t.s.selected,2);assert.equal(t.s.detail.id,2);
 t=setup();p=t.run();t.s.locationRef.current='another-tab';t.resolve({});await p;assert.equal(t.s.selected,1);
 t=setup();p=t.run();t.reject(new Error('409'));await assert.rejects(p,/409/);assert.equal(t.s.selected,1);assert.equal(t.s.loading.size,0);assert.deepEqual(t.s.calls.map(x=>x[0]),['recover']);
 assert.match(source,/恢复后立即匹配此商品/);assert.doesNotMatch(source,/已恢复到清洗结果，重新匹配后/);
 console.log('filtered recovery: queue and counts refresh, failure preservation, late cross-task/selection isolation passed');
})().catch(e=>{console.error(e);process.exitCode=1});
