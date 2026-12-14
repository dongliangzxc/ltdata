const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),ts=require('typescript');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
assert(!source.includes('page_size: 50'),'批量型号选择不能截断为50条');
assert.equal((source.match(/options=\{batchModelSelectOptions\}/g)||[]).length,2,'批量确认和失效重指定共享完整选项');
assert.equal((source.match(/if \(open\) void handleBatchModelSearch\(\)/g)||[]).length,2);
assert(source.includes("option?.searchText ?? ''"),'本地搜索应覆盖品牌、系列和型号名称');
const handler=source.slice(source.indexOf('const handleBatchModelSearch ='),source.indexOf('const closeCreateModelModal ='));
const code=ts.transpileModule(handler+'\nexport {handleBatchModelSearch}',{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
async function main(){
 const state={options:[],loading:false},seq={current:0};let resolve;let load=()=>new Promise(ok=>resolve=ok);
 const m={exports:{}};new Function('exports','batchModelSearchSeqRef','setBatchModelSearchLoading','modelOptionsLoader','batchModelCategory','message','setBatchModelOptions','modelOptionFromModel',code)(m.exports,seq,v=>state.loading=v,{load:cat=>{assert.equal(cat,'kids_smartwatch');return load()}},'kids_smartwatch',{info:()=>{}},v=>state.options=v,x=>x);
 const run=m.exports.handleBatchModelSearch;
 const first=run();seq.current++;resolve([{id:1}]);await first;assert.deepEqual(state.options,[],'关闭或跨任务后旧响应不能回填');
 load=async()=>[{id:171358,brand_code:'小天才',model_code:'待补'}];await run();assert.equal(state.options[0].id,171358);assert.equal(state.loading,false);
 load=async()=>{throw Error('第二页失败')};await run();assert.equal(state.loading,false,'失败后恢复加载状态，可重试');
 load=async()=>[{id:2}];await run();assert.deepEqual(state.options,[{id:2}]);
 const manual=JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'));assert(JSON.stringify(manual).includes('一键确认的完整型号列表'));
 const scope=source.slice(source.indexOf('const batchModelCategory ='),source.indexOf('const batchModelSelectOptions ='));
 const scopeCode=ts.transpileModule(scope+'\nexport {batchModelCategory}',{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText;
 function category(selectedJob,selectedJobId,reviewDetail){const mod={exports:{}};new Function('exports','selectedJob','selectedJobId','reviewDetail',scopeCode)(mod.exports,selectedJob,selectedJobId,reviewDetail);return mod.exports.batchModelCategory}
 assert.equal(category(undefined,485,{clean_job_id:485,category_code:'kids_smartwatch'}),'kids_smartwatch');
 assert.equal(category(undefined,485,{clean_job_id:486,category_code:'camera'}),undefined);
 assert.equal(category({category_code:'tablet'},485,{clean_job_id:485,category_code:'camera'}),'tablet');
 assert.equal(category(undefined,485,null),undefined);
 const noScope={exports:{}};let invoked=false,notice=false;new Function('exports','batchModelCategory','message','modelOptionsLoader',code)(noScope.exports,undefined,{info:()=>notice=true},{load:()=>{invoked=true}});await noScope.exports.handleBatchModelSearch();assert.equal(invoked,false);assert.equal(notice,true);
 console.log('batch model options integration, stale response, failure and retry passed');
}
main().catch(e=>{console.error(e);process.exitCode=1});
