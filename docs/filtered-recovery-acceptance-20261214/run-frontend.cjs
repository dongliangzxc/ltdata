const fs=require('node:fs'),path=require('node:path'),{spawnSync}=require('node:child_process');
const root=path.resolve(__dirname,'../..'),files=[];
function walk(p){for(const f of fs.readdirSync(p,{withFileTypes:true})){const x=path.join(p,f.name);if(f.isDirectory())walk(x);else if(x.endsWith('.test.cjs'))files.push(x)}}
walk(path.join(root,'frontend/src'));let failures=[];
for(const f of files){const r=spawnSync(process.execPath,[f],{cwd:path.join(root,'frontend'),encoding:'utf8'});console.log((r.status===0?'PASS ':'FAIL ')+path.relative(root,f));if(r.status!==0){failures.push(path.relative(root,f));console.log(r.stdout,r.stderr)}}
console.log(JSON.stringify({total:files.length,passed:files.length-failures.length,failures},null,2));process.exitCode=failures.length?1:0;
