"""Execute every frontend test file, keep all failures and per-file evidence."""
import json, os, subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/mapping-previous-month-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');results=[]
with (OUT/'frontend-final.log').open('w') as log:
 for test in sorted((ROOT/'frontend/src').rglob('*.test.cjs')):
  p=subprocess.run([NODE,str(test)],cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
  log.write(f'\nTEST {test.relative_to(ROOT)}\n{p.stdout}\nEXIT {p.returncode}\n');log.flush()
  results.append({'file':str(test.relative_to(ROOT)),'status':'passed' if p.returncode==0 else 'failed','returncode':p.returncode})
(OUT/'frontend-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(json.dumps({'passed':sum(x['status']=='passed' for x in results),'failed':sum(x['status']=='failed' for x in results)},ensure_ascii=False))
