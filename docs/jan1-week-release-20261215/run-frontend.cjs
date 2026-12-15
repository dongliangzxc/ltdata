const {spawnSync}=require('node:child_process'),fs=require('node:fs'),path=require('node:path');
const root=path.resolve(__dirname,'../..'),out=process.env.QA_RELEASE_DIR;
const walk=d=>fs.readdirSync(d,{withFileTypes:true}).flatMap(e=>e.isDirectory()?walk(path.join(d,e.name)):e.name.endsWith('.test.cjs')?[path.join(d,e.name)]:[]);
const results=walk(path.join(root,'frontend/src')).map(f=>{const r=spawnSync(process.execPath,[f],{encoding:'utf8',cwd:path.join(root,'frontend')});return{file:path.relative(root,f),status:r.status,output:r.stdout+r.stderr}});
fs.writeFileSync(path.join(out,'frontend-results.json'),JSON.stringify(results,null,2));console.log(JSON.stringify({passed:results.filter(x=>x.status===0).length,failed:results.filter(x=>x.status!==0).map(x=>x.file)}));if(results.some(x=>x.status!==0))process.exitCode=1;
