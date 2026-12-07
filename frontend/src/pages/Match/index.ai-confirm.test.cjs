const assert = require('node:assert/strict')
const fs = require('node:fs'), path = require('node:path')
const { pathToFileURL } = require('node:url')
;(async () => {
 const { runAiConfirmationBatch: run } = await import(pathToFileURL(path.join(__dirname,'utils/aiConfirmationBatch.mjs')))
 let inFlight=0,max=0,calls=[],results=[]
 const result=await run([1,2,3],{request:async id=>{calls.push(id);inFlight++;max=Math.max(max,inFlight);await Promise.resolve();inFlight--;return {id,outcome:id===2?'uncertain':'ai_confirmed',reason:'reason'}},shouldContinue:()=>true,onResult:r=>results.push(r)})
 assert.equal(max,1);assert.deepEqual(calls,[1,2,3]);assert.deepEqual(results.map(r=>r.outcome),['ai_confirmed','uncertain','ai_confirmed']);assert.equal(result.processed,3)
 calls=[];results=[];let stop=false
 await run([1,2,3],{request:async id=>{calls.push(id);stop=true;return {id,outcome:'ai_confirmed',reason:'ok'}},shouldContinue:()=>!stop,onResult:r=>results.push(r)})
 assert.deepEqual(calls,[1]);assert.equal(results.length,1,'stop allows the in-flight result and prevents the next request')
 for(const status of [401,403,429,502,503,504]) {
   calls=[];results=[]
   await run([1,2],{request:async id=>{calls.push(id);throw {response:{status,data:{detail:'error'}}}},shouldContinue:()=>true,onResult:r=>results.push(r)})
   assert.deepEqual(calls,[1]);assert.equal(results[0].reason,'error')
 }
 calls=[]
 await run([1,2],{request:async id=>{calls.push(id);if(id===1)throw {response:{status:409,data:{detail:'changed'}}};return {id,outcome:'attrs_pending',reason:'missing'}},shouldContinue:()=>true,onResult:()=>{}})
 assert.deepEqual(calls,[1,2],'a changed row does not abandon other independent selected records')
 for(const ids of [[],[1,1],[0],['1'],Array.from({length:51},(_,i)=>i+1)]) await assert.rejects(run(ids,{request:()=>{throw Error('must not call')},shouldContinue:()=>true,onResult:()=>{}}),RangeError)
 const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8')
 assert.match(source,/key: 'ai_confirmed', label: '模型确认'/)
 assert.match(source,/summary\.confirmed \+ \(summary\.ai_confirmed \?\? 0\)/)
 const component=fs.readFileSync(path.join(__dirname,'components/AiConfirmAction.tsx'),'utf8')
 assert.match(component,/mounted\.current = false; stop\.current = true/)
 assert.match(component,/缺必填属性的进入待补属性/)
 console.log('AI batch: serial execution, uncertain, stop, provider errors, conflicts, bounds and grouping passed')
})().catch(e=>{console.error(e);process.exitCode=1})
