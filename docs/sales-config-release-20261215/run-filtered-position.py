"""Independent fresh database for filtered ordering/continuation after review passed."""
from pathlib import Path
import os,sys,json,subprocess,time,socket
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])/'position-final';OUT.mkdir(parents=True,exist_ok=True)
with socket.socket() as s:s.bind(('127.0.0.1',0));port=s.getsockname()[1]
env={**os.environ,'QA_SOURCE_ROOT':str(ROOT),'QA_OUTPUT_DIR':str(OUT),'QA_PORT':str(port)};node=os.environ.get('QA_NODE','/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node');code=ROOT/'docs/filtered-position-acceptance-20261214'
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([sys.executable,str(code/'server.py')],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
 try:
  for _ in range(200):
   if server.poll() is not None:raise RuntimeError('Server stopped')
   try:
    if urlopen(f'http://127.0.0.1:{port}/health',timeout=1).status==200:break
   except OSError:pass
   time.sleep(.1)
  else:raise RuntimeError('Server startup timeout')
  for cmd,name in [([sys.executable,str(code/'snapshot.py')],'snapshot.log'),([node,str(code/'browser.cjs')],'browser.log'),([sys.executable,str(code/'check-data.py')],'data-check.log')]:
   with (OUT/name).open('w') as f:subprocess.run(cmd,cwd=ROOT,env=env,stdout=f,stderr=subprocess.STDOUT,check=True)
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Filtered acceptance passed:',OUT)
