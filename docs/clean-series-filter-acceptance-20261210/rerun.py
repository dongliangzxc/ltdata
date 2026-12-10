"""Build both UI versions and run browser/API/SQL acceptance in fresh disposable DBs."""
import os,subprocess,time,urllib.request,json,shutil
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/clean-series-filter-20261210'));OUT.mkdir(parents=True,exist_ok=True)
NODE=Path(os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node'));PYTHON=ROOT/'backend/.venv/bin/python'
def run(args,log,cwd=ROOT):
 with (OUT/log).open('w') as f:subprocess.run([str(x) for x in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True)
for port in [8081,8082]:
 try:urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=1)
 except Exception:pass
 else:raise SystemExit(f'{port} occupied; stop the previous isolated test server.')
run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend')
run([NODE,'node_modules/vite/bin/vite.js','build'],'build.log',ROOT/'frontend')
baseline=OUT/'baseline-ui/frontend'
if not (OUT/'before/frontend/src/pages/Match/index.tsx').is_file():raise FileNotFoundError('Preserve outputs/clean-series-filter-20261210/before to repeat the exact layout baseline.')
if not baseline.is_dir():
 shutil.copytree(ROOT/'frontend',baseline,ignore=shutil.ignore_patterns('node_modules','dist'))
 (baseline/'node_modules').symlink_to(ROOT/'frontend/node_modules',target_is_directory=True)
for p in (OUT/'before/frontend').rglob('*'):
 if p.is_file():shutil.copyfile(p,baseline/p.relative_to(OUT/'before/frontend'))
run([NODE,'node_modules/vite/bin/vite.js','build'],'baseline-build.log',baseline)
servers=[];logs=[]
try:
 for port,output,dist in [(8081,OUT,ROOT/'frontend/dist'),(8082,OUT/'baseline',baseline/'dist')]:
  log=(OUT/f'server-{port}.log').open('w');logs.append(log)
  server=subprocess.Popen([str(PYTHON),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'QA_PORT':str(port),'QA_OUTPUT_DIR':str(output),'QA_DIST':str(dist)});servers.append(server)
  for _ in range(120):
   if server.poll() is not None:raise RuntimeError(f'Isolated server {port} stopped')
   try:urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=1);break
   except Exception:time.sleep(.25)
  else:raise RuntimeError('Isolated server timed out')
 run([NODE,CODE/'browser.cjs'],'browser.log')
 run([PYTHON,CODE/'check-data.py'],'data-check.log')
finally:
 for server in servers:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
 for log in logs:log.close()
print('Browser, real API, SQL and manual acceptance passed:',OUT)
