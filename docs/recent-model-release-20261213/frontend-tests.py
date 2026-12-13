"""Run every frontend test, typecheck and build the exact release worktree."""
import os, subprocess, json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ['QA_RELEASE_DIR']);OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
results=[]
with (OUT/'frontend-tests.log').open('w') as log:
 for file in sorted((ROOT/'frontend/src').rglob('*.test.cjs')):
  result=subprocess.run([NODE,str(file)],cwd=ROOT/'frontend',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
  log.write(str(file.relative_to(ROOT))+'\n'+result.stdout+'\n');log.flush()
  results.append({'file':str(file.relative_to(ROOT)),'exit_code':result.returncode})
(OUT/'frontend-tests.json').write_text(json.dumps(results,indent=2))
assert not any(result['exit_code'] for result in results),[r for r in results if r['exit_code']]
for args,name in [(['node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log'),(['node_modules/vite/bin/vite.js','build','--outDir',str(OUT/'ui')],'build.log')]:
 with (OUT/name).open('w') as log:subprocess.run([NODE,*args],cwd=ROOT/'frontend',stdout=log,stderr=subprocess.STDOUT,check=True)
print('All frontend tests, typecheck and build passed:',len(results))
