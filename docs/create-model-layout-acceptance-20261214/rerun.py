"""Build current UI, run real Playwright/API acceptance on disposable SQLite, stop server."""
import os,subprocess,time,urllib.request,socket
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/create-model-layout-20261214'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PYTHON=ROOT/'backend/.venv/bin/python'
SOURCE=Path(os.environ.get('QA_SOURCE_ROOT',ROOT))
PORT=int(os.environ.get('QA_PORT','8124'))
with socket.socket() as s:
 if s.connect_ex(('127.0.0.1',PORT))==0:raise SystemExit(f'Port {PORT} occupied')
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env={**os.environ,'QA_OUTPUT_DIR':str(OUT)})
if os.environ.get('QA_USE_EXISTING_BUILD') != '1':
 run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',SOURCE/'frontend')
 run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',OUT/'dist'],'build.log',SOURCE/'frontend')
else:
 assert (OUT/'dist/index.html').is_file(), 'Existing isolated build required'
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'QA_PORT':str(PORT),'QA_OUTPUT_DIR':str(OUT),'QA_BACKEND_ROOT':os.environ.get('QA_BACKEND_ROOT',str(SOURCE/'backend'))})
 try:
  for _ in range(720):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Server timeout')
  run([NODE,CODE/'browser.cjs'],'browser.log')
  if os.environ.get('QA_SKIP_DATA_CHECK') != '1':run([PYTHON,CODE/'check-data.py'],'data-check.log')
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Targeted browser smoke passed (SQL skipped):' if os.environ.get('QA_SKIP_DATA_CHECK') == '1' else 'Browser/API/SQL acceptance passed:',OUT)
