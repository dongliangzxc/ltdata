"""Build first, then start a fresh isolated app and execute actual Playwright flows."""
import os,sys,subprocess,json,time
from pathlib import Path
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/sales-amount-sort-20261214/browser-verified'))
DIST=Path(os.environ.get('QA_DIST',ROOT/'outputs/sales-amount-sort-20261214/dist'))
OUT.mkdir(parents=True,exist_ok=True);(OUT/'environment.json').unlink(missing_ok=True)
assert (DIST/'index.html').exists()
env={**os.environ,'QA_OUTPUT_DIR':str(OUT),'QA_DIST':str(DIST)}
NODE=os.environ.get('QA_NODE','/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node')
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([sys.executable,str(ROOT/'docs/sales-amount-sort-acceptance-20261214/server.py')],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(300):
   if server.poll() is not None:raise RuntimeError('Server exited; inspect server.log')
   try:
    info=json.loads((OUT/'environment.json').read_text())
    if urlopen(info['url']+'/health',timeout=1).status==200:break
   except (OSError,ValueError):pass
   time.sleep(.1)
  else:raise RuntimeError('Server not ready')
  commands=[([NODE,str(ROOT/'docs/sales-amount-sort-acceptance-20261214/browser.cjs')],'browser.log')]
  if not os.environ.get('QA_CASES'):commands.append(([sys.executable,str(ROOT/'docs/sales-amount-sort-acceptance-20261214/check-data.py')],'data-check.log'))
  for cmd,name in commands:
   with (OUT/name).open('w') as output:subprocess.run(cmd,cwd=ROOT,env=env,stdout=output,stderr=subprocess.STDOUT,check=True)
   print(name,'passed',flush=True)
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
