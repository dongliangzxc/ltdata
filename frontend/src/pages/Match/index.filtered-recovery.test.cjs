const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
const handler=source.slice(source.indexOf('  const handleRecoverFilteredItem ='),source.indexOf('  const handlePublish ='));
function setup(){
 const location={key:'initial'},s={loading:new Set(),selected:1,detail:{id:1},calls:[],jobRef:{current:7},locationRef:{current:location},navigation:null};let resolve,reject;const response=new Promise((yes,no)=>{resolve=yes;reject=no});
 const env={filteredActionBusyRef:{current:false},setFilteredActionBusy:()=>{},filteredSelectionScopeRef:{current:'scope'},filteredSelectionScope:'scope',setSelectedFilteredIds:()=>{},recoverFilteredItem:id=>{s.calls.push(['recover',id]);return response},message:{success:x=>s.calls.push(['success',x]),error:()=>{}},activeTab:'filtered',selectedJobId:7,selectedFilteredId:1,filteredQueryKey:'q',filteredData:{filteredQueryKey:'q',items:[{id:1},{id:2}]},filteredLocation:location,filteredLocationRef:s.locationRef,
 transferNoticeJobRef:s.jobRef,setRecoveringFilteredIds:f=>s.loading=f(s.loading),setFilteredNavigation:value=>s.navigation=typeof value==='function'?value(s.navigation):value,
 refreshJobs:()=>s.calls.push(['jobs']),refreshFiltered:()=>s.calls.push(['filtered']),refreshFilteredAsync:()=>{s.calls.push(['filtered-async']);return Promise.resolve({items:[{id:2}],total:1})},refreshPending:()=>s.calls.push(['pending']),fetchSummary:()=>s.calls.push(['summary'])};
 vm.runInNewContext(ts.transpileModule(handler+'\nglobalThis.handle=handleRecoverFilteredItem;', {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,env);return{s,run:()=>env.handle({id:1,clean_job_id:7}),resolve,reject};
}
(async()=>{
 let t=setup(),p=t.run();assert(t.s.loading.has(1));t.resolve({});await p;assert.equal(t.s.selected,1,'selection changes only after the actual list refresh');assert.equal(t.s.navigation.itemId,1);assert.equal(t.s.loading.size,0);assert.deepEqual(t.s.calls.filter(x=>x[0]!=='success').map(x=>x[0]),['recover','jobs','pending','summary','filtered-async']);
 t=setup();p=t.run();t.s.jobRef.current=8;t.s.selected=2;t.s.detail={id:2};t.resolve({});await p;assert.equal(t.s.selected,2);assert.equal(t.s.detail.id,2);assert.deepEqual(t.s.calls.filter(x=>x[0]!=='success').map(x=>x[0]),['recover','jobs']);assert.equal(t.s.navigation,null);
 t=setup();p=t.run();t.s.selected=2;t.s.detail={id:2};t.s.locationRef.current={key:'selected-2'};t.resolve({});await p;assert.equal(t.s.selected,2);assert.equal(t.s.detail.id,2);assert.equal(t.s.navigation,null);assert(t.s.calls.some(x=>x[0]==='filtered'));
 t=setup();p=t.run();t.s.locationRef.current={key:'another-tab'};t.resolve({});await p;assert.equal(t.s.selected,1);assert.equal(t.s.navigation,null);
 t=setup();p=t.run();t.reject(Error('409'));await p;assert.equal(t.s.selected,1);assert.equal(t.s.loading.size,0);assert.deepEqual(t.s.calls.map(x=>x[0]),['recover']);
 assert.match(source,/恢复后立即匹配此商品/);assert.doesNotMatch(source,/已恢复到清洗结果，重新匹配后/);console.log('filtered recovery: immediate-match messaging, queue/count refresh, failure preservation and late task/selection isolation passed');
})().catch(e=>{console.error(e);process.exitCode=1});
