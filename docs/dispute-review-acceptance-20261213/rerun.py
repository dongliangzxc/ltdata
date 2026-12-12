"""Real current build + real APIs/Playwright on disposable SQLite; no production writes."""
import os, subprocess, time, urllib.request, socket, shutil
from pathlib import Path
CODE=Path(__file__).resolve().parent; ROOT=Path(os.environ.get('QA_SOURCE_ROOT',CODE.parents[1]))
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/dispute-review-20261213'));OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
PYTHON=ROOT/'backend/.venv/bin/python'; PORT=int(os.environ.get('QA_PORT','8094'))
ENV={**os.environ,'QA_OUTPUT_DIR':str(OUT),'QA_SOURCE_ROOT':str(ROOT),'QA_PORT':str(PORT),'QA_DIST':os.environ.get('QA_DIST',str(OUT/'ui'))}
with socket.socket() as s:
 if s.connect_ex(('127.0.0.1',PORT))==0:raise RuntimeError('QA port occupied')
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run(list(map(str,args)),cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env=ENV)
if os.environ.get('QA_REUSE_BUILD')!='1':
 run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend')
 run([NODE,'node_modules/vite/bin/vite.js','build','--outDir',OUT/'ui'],'build.log',ROOT/'frontend')
elif 'QA_DIST' not in os.environ:
 ENV['QA_DIST']=str(ROOT/'frontend/dist')
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(PYTHON),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env=ENV)
 try:
  for _ in range(600):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{PORT}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Server timeout')
  if not os.environ.get('QA_RESUME_ENV'):
   # Re-run existing autosave/candidate/create/batch/model-view/permissions/manual flows.
   prior=ROOT/'docs/clean-model-autosave-acceptance-20261212'
   run([NODE,CODE/'regression-browser.cjs'],'regression-browser.log')
   run([NODE,prior/'browser-downstream.cjs'],'regression-downstream.log')
   run([PYTHON,prior/'check-data.py'],'regression-data-check.log')
   run([PYTHON,CODE/'check-data.py','--before'],'dispute-data-before.log')
  else:
   prior_out=Path(os.environ['QA_RESUME_ENV']).parent
   for name in ['dispute-data-before.json','dispute-results.xlsx','dispute-manual.md']:
    if (prior_out/name).is_file():shutil.copy2(prior_out/name,OUT/name)
  run([NODE,CODE/'browser.cjs'],'dispute-browser.log')
  run([NODE,CODE/'related-browser.cjs'],'related-browser.log')
  run([PYTHON,CODE/'check-data.py'],'dispute-data-check.log')
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Regression and dispute browser/API/SQL acceptance passed:',OUT)
