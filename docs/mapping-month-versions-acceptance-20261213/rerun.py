"""Build a dedicated UI bundle, start disposable real backend, run browser and DB checks."""
import os, subprocess, time, urllib.request
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1];OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/mapping-previous-month-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PYTHON=str(ROOT/'backend/.venv/bin/python')
subprocess.run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],cwd=ROOT/'frontend',check=True)
subprocess.run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',str(OUT/'dist')],cwd=ROOT/'frontend',check=True)
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([PYTHON,str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(100):
   if server.poll() is not None:raise RuntimeError('Server failed; stop any old 8119 preview first')
   try:urllib.request.urlopen('http://127.0.0.1:8119/health',timeout=1);break
   except OSError:time.sleep(.2)
  else:raise TimeoutError('Server not ready')
  subprocess.run([NODE,str(CODE/'browser.cjs')],cwd=ROOT,check=True)
  if not os.environ.get('QA_ONLY'):
   subprocess.run([PYTHON,str(CODE/'check-data.py')],cwd=ROOT,check=True)
   subprocess.run([PYTHON,str(CODE/'worker-check.py')],cwd=ROOT,check=True)
   subprocess.run([PYTHON,str(CODE/'check-data.py')],cwd=ROOT,check=True)
 finally:server.terminate();server.wait(timeout=10)
