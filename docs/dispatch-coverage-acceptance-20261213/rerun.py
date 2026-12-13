"""Build current UI, launch disposable real server, run Playwright and SQL/export checks."""
import os,subprocess,time,socket,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];CODE=Path(__file__).resolve().parent;OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/dispatch-coverage-20261213')));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PY=ROOT/'backend/.venv/bin/python';PORT=int(os.environ.get('QA_PORT','8123'))
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run(list(map(str,args)),cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True)
with socket.socket() as s:
 if s.connect_ex(('127.0.0.1',PORT))==0:raise SystemExit('Port occupied')
if os.environ.get('QA_REUSE_BUILD')!='1':
 run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend')
 run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',str(OUT/'frontend-dist')],'build.log',ROOT/'frontend')
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PY),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(240):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Server timeout')
  run([NODE,CODE/'browser.cjs'],'browser.log')
  run([PY,CODE/'check-data.py'],'data-check.log')
 finally:
  server.terminate();server.wait(timeout=15)
print('Acceptance passed:',OUT)
