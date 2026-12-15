"""Execute every front-end regression, preserving every failure."""
import os,subprocess,json,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];frontend=Path(sys.argv[1]).resolve() if len(sys.argv)>1 else ROOT/'frontend';prefix=Path(sys.argv[2]).resolve() if len(sys.argv)>2 else ROOT/'outputs/batch-model-options-20261214/frontend-full';prefix.parent.mkdir(parents=True,exist_ok=True)
node=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');results=[]
with prefix.with_suffix('.log').open('w') as log:
 for p in sorted((frontend/'src').rglob('*.test.cjs')):
  r=subprocess.run([node,str(p)],stdout=log,stderr=subprocess.STDOUT);results.append({'file':str(p.relative_to(frontend)),'exit':r.returncode})
prefix.with_suffix('.json').write_text(json.dumps(results,indent=2));print(json.dumps({'files':len(results),'failed':[r for r in results if r['exit']]}))
sys.exit(any(r['exit'] for r in results))
