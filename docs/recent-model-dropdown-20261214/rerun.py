"""Build current UI, run real Playwright/API acceptance on disposable SQLite, stop server."""
import os,subprocess,time,urllib.request,socket
from pathlib import Path
CODE=Path(__file__).resolve().parent;RELEASE=CODE;CODE=CODE.parent/'recent-model-acceptance-20261212';ROOT=Path(os.environ.get('QA_SOURCE_ROOT',CODE.parents[1]))
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/recent-model-20261212'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PYTHON=Path(os.environ.get('QA_PYTHON',str(Path(__file__).resolve().parents[2]/'backend/.venv/bin/python')))
PORT=int(os.environ.get('QA_PORT','18768'))
DIST=Path(os.environ.get('QA_DIST',OUT/'dist'))
os.environ['QA_DIST']=str(DIST)
with socket.socket() as s:
 if s.connect_ex(('127.0.0.1',PORT))==0:raise SystemExit(f'Port {PORT} occupied')
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env={**os.environ,'QA_OUTPUT_DIR':str(OUT)})
if os.environ.get('QA_REUSE_BUILD') != '1':
 run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend')
 run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',str(DIST)],'build.log',ROOT/'frontend')
elif not (DIST/'index.html').is_file():raise RuntimeError('No isolated build to reuse')
(OUT/'environment.json').unlink(missing_ok=True)
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'QA_PORT':str(PORT),'QA_OUTPUT_DIR':str(OUT)})
 try:
  for _ in range(360):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   if not (OUT/'environment.json').exists():time.sleep(.25);continue
   try:urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Server timeout')
  run([NODE,RELEASE/'browser.cjs'],'browser.log')
  run([PYTHON,CODE/'check-data.py'],'data-check.log')
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Browser/API/SQL acceptance passed:',OUT)
