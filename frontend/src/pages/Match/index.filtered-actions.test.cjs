const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
const handler=source.slice(source.indexOf('  const handleFilteredAction ='),source.indexOf('  const handleRecoverFilteredItem ='));
function setup(){
 const s={selected:new Set([1,2]),detail:{id:1},id:1,busy:false,calls:[],job:{current:7},scope:{current:'scope'},location:{current:'loc'},lock:{current:false}};
 let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b});
 const env={selectedJobId:7,filteredSelectionScope:'scope',reviewLocationKey:'loc',filteredSelectionScopeRef:s.scope,reviewLocationRef:s.location,transferNoticeJobRef:s.job,filteredActionBusyRef:s.lock,
  setFilteredActionBusy:x=>s.busy=x,recoverFilteredItemsBatch:(...args)=>{s.calls.push(['recover',...args]);return promise},excludeFilteredItem:id=>{s.calls.push(['exclude',id]);return promise},
  message:{warning:x=>s.calls.push(['warning',x]),success:x=>s.calls.push(['success',x])},setSelectedFilteredIds:f=>s.selected=f(s.selected),setSelectedFilteredId:f=>s.id=f(s.id),setFilteredDetail:f=>s.detail=f(s.detail),
  refreshJobs:()=>s.calls.push(['jobs']),refreshFiltered:()=>s.calls.push(['filtered']),refreshPending:()=>s.calls.push(['pending']),fetchSummary:()=>s.calls.push(['summary'])};
 vm.runInNewContext(ts.transpileModule(handler+'\nglobalThis.run=handleFilteredAction;', {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,env);
 return {s,run:env.run,resolve,reject};
}
(async()=>{
 let t=setup(),p=t.run([1]);assert.equal(t.s.busy,true);await t.run([2]);assert.equal(t.s.calls.length,1);t.resolve({data:{recovered:1}});await p;
 assert.deepEqual([...t.s.selected],[2]);assert.equal(t.s.detail,null);assert.equal(t.s.id,null);assert.equal(t.s.busy,false);assert.equal(t.s.lock.current,false);
 assert.deepEqual(t.s.calls.filter(c=>c[0]!=='success').map(c=>c[0]),['recover','jobs','filtered','pending','summary']);assert.equal(t.s.calls[0][2],7);
 t=setup();p=t.run([1],true);t.resolve({data:{excluded:1}});await p;assert.equal(t.s.calls[0][0],'exclude');
 t=setup();p=t.run([1]);t.reject(new Error('409'));await p;assert.deepEqual([...t.s.selected],[1,2]);assert.equal(t.s.detail.id,1);assert.equal(t.s.busy,false);assert.deepEqual(t.s.calls.map(c=>c[0]),['recover']);
 t=setup();p=t.run([1]);t.s.job.current=8;t.resolve({data:{recovered:1}});await p;assert.deepEqual([...t.s.selected],[1,2]);assert.equal(t.s.detail.id,1);assert.equal(t.s.calls.length,3);
 t=setup();p=t.run([1]);t.s.scope.current='new';t.s.location.current='new';t.resolve({data:{recovered:0}});await p;assert.deepEqual([...t.s.selected],[1,2]);assert.equal(t.s.detail.id,1);
 t=setup();await t.run([]);assert.equal(t.s.calls.length,0);await t.run(Array(501).fill(1));assert.equal(t.s.calls[0][0],'warning');
 assert.match(source,/useEffect\(\(\) => \{ setSelectedFilteredIds\(new Set\(\)\) \}, \[filteredSelectionScope\]\)/);
 assert.match(source,/filteredData\?\.filteredQueryKey !== filteredQueryKey/);
 assert.match(source,/Math.ceil\(\(filteredData\?\.total \?\? 0\) \/ 20\)/);
 for(const text of ['确认排除此干扰项','确认批量恢复','全选当前页','清空勾选'])assert.ok(source.includes(text));
 console.log('Filtered actions: batch scope, serialization, counts, partial/empty success, failure preservation, late responses and selection boundaries passed');
})().catch(e=>{console.error(e);process.exitCode=1});
