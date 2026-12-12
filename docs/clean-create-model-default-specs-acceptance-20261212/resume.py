"""Rebuild the latest manual and resume checks 14–17 in the existing disposable DB."""
import os,subprocess,socket,time,urllib.request
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-create-model-default-specs-20261212'));NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PY=ROOT/'backend/.venv/bin/python';port=int(os.environ.get('QA_PORT','8094'))
with socket.socket() as sock:
 if sock.connect_ex(('127.0.0.1',port))==0:raise RuntimeError('QA port occupied')
env={**os.environ,'QA_OUTPUT_DIR':str(OUT),'QA_PORT':str(port),'QA_TRACE_SUFFIX':'-resume'}
if os.environ.get('QA_RESUME_SKIP_BUILD')!='1':
 with (OUT/'build-manual-refresh.log').open('w') as log:subprocess.run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',str(OUT/'dist')],cwd=ROOT/'frontend',stdout=log,stderr=subprocess.STDOUT,check=True)
with (OUT/'resume-server.log').open('w') as log:
 server=subprocess.Popen([str(PY),str(CODE/'resume-server.py')],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(720):
   if server.poll() is not None:raise RuntimeError('QA server stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('QA server startup timed out')
  with (OUT/'browser-resume.log').open('w') as f:subprocess.run([NODE,str(CODE/'browser.cjs')],cwd=ROOT,env={**env,'RESUME_FROM':os.environ.get('RESUME_FROM','14')},stdout=f,stderr=subprocess.STDOUT,check=True)
  with (OUT/'data-check.log').open('w') as f:subprocess.run([str(PY),str(CODE/'check-data.py')],cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Final browser/manual/API/SQL checks passed')
