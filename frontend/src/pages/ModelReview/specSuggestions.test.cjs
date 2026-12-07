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
