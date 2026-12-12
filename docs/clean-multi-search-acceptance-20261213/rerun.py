"""Build current UI, run real Playwright/API acceptance on disposable SQLite, stop server."""
import os,subprocess,time,urllib.request,socket
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=Path(os.environ.get('QA_SOURCE_ROOT',CODE.parents[1]))
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-multi-search-20261213'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PYTHON=Path(__file__).resolve().parents[2]/'backend/.venv/bin/python'
PORT=int(os.environ.get('QA_PORT','8097'))
DIST=Path(os.environ.get('QA_DIST',OUT/'ui'))
with socket.socket() as s:
 if s.connect_ex(('127.0.0.1',PORT))==0:raise SystemExit(f'Port {PORT} occupied')
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env={**os.environ,'QA_OUTPUT_DIR':str(OUT)})
if os.environ.get('QA_SKIP_BUILD') == '1':
 if not (DIST/'index.html').is_file():raise SystemExit('QA_SKIP_BUILD requires an existing QA_DIST build')
else:
 run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend')
 run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',DIST],'build.log',ROOT/'frontend')
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),os.environ.get('QA_SERVER_SCRIPT',str(CODE/'server.py'))],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'QA_PORT':str(PORT),'QA_OUTPUT_DIR':str(OUT),'QA_DIST':str(DIST)})
 try:
  for _ in range(180):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Server timeout')
  run([NODE,os.environ.get('QA_BROWSER_SCRIPT',CODE/'browser.cjs')],'browser.log')
  if not os.environ.get('QA_BROWSER_SCRIPT'):
   run([NODE,CODE/'rules-browser.cjs'],'rules-browser.log')
  run([PYTHON,os.environ.get('QA_DATA_SCRIPT',CODE/'check-data.py')],'data-check.log')
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Browser/API/SQL acceptance passed:',OUT)
