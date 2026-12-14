"""Run current-source build and real-browser acceptance against disposable SQLite."""
import os,subprocess,time,socket,urllib.request,json,hashlib
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=Path(os.environ.get('QA_SOURCE_ROOT',CODE.parents[1]));OUT=Path(os.environ.get('QA_OUTPUT_DIR',CODE.parents[1]/'outputs/filtered-position-20261214'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PYTHON=Path(os.environ.get('QA_PYTHON',str(CODE.parents[1]/'backend/.venv/bin/python')));PORT=int(os.environ.get('QA_PORT','8127'))
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env={**os.environ,'QA_SOURCE_ROOT':str(ROOT),'QA_OUTPUT_DIR':str(OUT),'QA_PORT':str(PORT)})
with socket.socket() as s:
 if s.connect_ex(('127.0.0.1',PORT))==0:raise SystemExit(f'Port {PORT} occupied')
if os.environ.get('QA_REUSE_BUILD')!='1':
 run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend');run([NODE,'node_modules/vite/bin/vite.js','build'],'build.log',ROOT/'frontend')
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'QA_SOURCE_ROOT':str(ROOT),'QA_OUTPUT_DIR':str(OUT),'QA_PORT':str(PORT)})
 try:
  for _ in range(240):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Server timeout')
  run([NODE,CODE/'review-browser.cjs'],'review-browser.log');run([PYTHON,CODE/'review-check-data.py'],'review-data-check.log')
  run([PYTHON,CODE/'snapshot.py'],'snapshot.log')
  run([NODE,CODE/'browser.cjs'],'browser.log');run([PYTHON,CODE/'check-data.py'],'data-check.log')
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Acceptance passed:',OUT)
