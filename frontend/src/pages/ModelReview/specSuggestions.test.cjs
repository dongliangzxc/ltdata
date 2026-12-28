const assert=require('node:assert/strict'),fs=require('node:fs'),ts=require('typescript'),path=require('node:path');
const m={};new Function('exports',ts.transpileModule(fs.readFileSync(path.join(__dirname,'specSuggestions.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText)(m);
(async()=>{
 let timers=new Map(),next=0,loads=[],values=[],errors=0;
 const search=m.createSpecSearch(q=>new Promise((resolve,reject)=>loads.push({q,resolve,reject})),v=>values.push(v),()=>errors++,fn=>{timers.set(++next,fn);return next},id=>timers.delete(id));
 const flush=async()=>{for(const [id,fn]of timers){timers.delete(id);fn()}await Promise.resolve();await Promise.resolve()};
 search.search('old');search.search('new');await flush();assert.deepEqual(loads.map(x=>x.q),['new'],'Debounce sends only latest input');
 search.search('newer');loads[0].resolve(['obsolete']);await flush();assert(!values.some(x=>x.includes('obsolete')),'Ignore old response even in debounce gap');
 loads[1].resolve(['current']);await flush();assert.deepEqual(values.at(-1),['current']);
 search.search('clear');await flush();search.search(' ');loads[2].resolve(['obsolete']);await flush();assert.deepEqual(values.at(-1),[]);
 search.search('close');await flush();search.cancel();loads[3].reject(new Error('old request'));await flush();assert.equal(errors,0,'Unmount errors ignored');
 search.search('fail');await flush();loads[4].reject(new Error('network'));await flush();assert.equal(errors,1);
 search.search('x'.repeat(201));await flush();assert.equal(loads.length,5,'Long free text stays editable without invalid suggestion request');
 assert.deepEqual(m.enumValues('A，B; A\nC；'),['A','B','C']);assert.deepEqual(m.enumValues(null),[]);
 console.log('Spec suggestions: debounce, racing responses, clearing, disposal, failure and enum tokens passed');
})().catch(e=>{console.error(e);process.exitCode=1});

;(async () => {
  const requests = [], results = []
  let run
  const search = m.createSpecSearch(keyword => new Promise(resolve => requests.push({ keyword, resolve })),
    values => results.push(values), () => assert.fail('Unexpected error'), fn => { run = fn; return 1 }, () => { run = undefined })
  search.search('', true)
  run()
  assert.equal(requests[0].keyword, '', 'focus can browse without a model')
  search.search(' 盒 ', true)
  requests[0].resolve(['旧候选'])
  await Promise.resolve()
  assert.deepEqual(results.at(-1), [])
  run()
  assert.equal(requests[1].keyword, '盒')
  search.cancel()
  requests[1].resolve(['前一个任务'])
  await Promise.resolve()
  assert.deepEqual(results.at(-1), [])
  search.search(' ', false)
  assert.equal(run, undefined, 'old editor never browses on empty search')
  console.log('Create dialog browse, search, stale and cross-task isolation passed')
})().catch(error => { console.error(error); process.exitCode = 1 })
