"""Rebuild and rerun isolated acceptance. Stop an existing :8079 preview first."""
import os,subprocess,time,urllib.request
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/overseas-fuzzy-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
PYTHON=ROOT/'backend/.venv/bin/python'
NODE=Path('/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
if os.environ.get('QA_SKIP_BUILD') != '1': subprocess.run([str(NODE),'node_modules/typescript/bin/tsc','--noEmit'],cwd=ROOT/'frontend',check=True)
if os.environ.get('QA_SKIP_BUILD') != '1': subprocess.run([str(NODE),'node_modules/vite/bin/vite.js','build'],cwd=ROOT/'frontend',check=True)
subprocess.run([str(PYTHON),str(CODE/'fixtures.py')],cwd=ROOT,check=True)
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),str(CODE/'preview-server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(60):
   if server.poll() is not None:raise RuntimeError('Preview failed; see server.log')
   try:
    urllib.request.urlopen('http://127.0.0.1:8079/health',timeout=1);break
   except OSError:time.sleep(.25)
  else:raise TimeoutError('Preview not ready')
  subprocess.run([str(NODE),str(CODE/'browser.cjs')],cwd=ROOT,check=True)
  subprocess.run([str(PYTHON),str(CODE/'check-evidence.py')],cwd=ROOT,check=True)
 finally:
  server.terminate();server.wait(timeout=10)
