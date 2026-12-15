const fs=require('node:fs'),path=require('node:path'),{spawnSync}=require('node:child_process');
const root=path.resolve(__dirname,'../..'),out=path.join(root,'outputs/sales-amount-sort-20261214'),baseline=process.argv.includes('--baseline'),source=baseline?path.join(out,'baseline'):root,files=[];
function walk(p){for(const f of fs.readdirSync(p,{withFileTypes:true})){const x=path.join(p,f.name);if(f.isDirectory())walk(x);else if(x.endsWith('.test.cjs'))files.push(x)}}
walk(path.join(source,'frontend/src'));const results=[];
for(const f of files){const r=spawnSync(process.execPath,[f],{cwd:path.join(source,'frontend'),encoding:'utf8'});results.push({file:path.relative(source,f),status:r.status===0?'passed':'failed',output:r.status===0?'':r.stdout+r.stderr});console.log((r.status===0?'PASS ':'FAIL ')+path.relative(source,f))}
fs.writeFileSync(path.join(out,baseline?'frontend-baseline.json':'frontend-results.json'),JSON.stringify(results,null,2));const failures=results.filter(x=>x.status==='failed');console.log(JSON.stringify({total:results.length,passed:results.length-failures.length,failures:failures.map(x=>x.file)},null,2));process.exitCode=failures.length?1:0;
