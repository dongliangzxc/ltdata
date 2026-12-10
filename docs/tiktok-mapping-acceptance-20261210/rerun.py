"""Rebuild, use the original TK_SAMPLE and start fresh isolated acceptance."""
import subprocess,time,urllib.request
from pathlib import Path
OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1]
PYTHON=ROOT/'backend/.venv/bin/python';NODE=Path('/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
subprocess.run([str(NODE),'node_modules/typescript/bin/tsc','--noEmit'],cwd=ROOT/'frontend',check=True)
subprocess.run([str(NODE),'node_modules/vite/bin/vite.js','build'],cwd=ROOT/'frontend',check=True)
subprocess.run([str(PYTHON),str(OUT/'fixtures.py')],cwd=ROOT,check=True)
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),str(OUT/'preview-server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(100):
   if server.poll() is not None:raise RuntimeError('Server failed; stop existing 8049 preview first')
   try:urllib.request.urlopen('http://127.0.0.1:8049/health',timeout=1);break
   except OSError:time.sleep(.2)
  else:raise TimeoutError('Server not ready')
  subprocess.run([str(NODE),str(OUT/'browser.cjs')],cwd=ROOT,check=True)
  subprocess.run([str(PYTHON),str(OUT/'check-evidence.py')],cwd=ROOT,check=True)
 finally:server.terminate();server.wait(timeout=10)
