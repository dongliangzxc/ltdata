"""Build current UI and rerun the real browser/API/data acceptance in fresh DBs."""
import os,subprocess,time,urllib.request,json
from pathlib import Path
SCRIPTS=Path(__file__).resolve().parent;ROOT=SCRIPTS.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/model-series-display-20261210')));OUT.mkdir(parents=True,exist_ok=True)
NODE=Path(os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node'))
PYTHON=ROOT/'backend/.venv/bin/python'
def run(args,log,cwd=ROOT):
    with (OUT/log).open('w') as f:subprocess.run([str(a) for a in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True)
# Fail early instead of attaching to an existing environment on the same port.
try:
    urllib.request.urlopen('http://127.0.0.1:8079/health',timeout=1)
except Exception:pass
else:raise SystemExit('8079 is occupied; stop the previous isolated server first.')
run([NODE,'node_modules/typescript/bin/tsc','--noEmit'],'typecheck.log',ROOT/'frontend')
run([NODE,'node_modules/vite/bin/vite.js','build'],'build.log',ROOT/'frontend')
with (OUT/'server.log').open('w') as f:
    server=subprocess.Popen([str(PYTHON),str(SCRIPTS/'server.py')],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            if server.poll() is not None:raise RuntimeError('isolated server stopped; inspect server.log')
            try:
                urllib.request.urlopen('http://127.0.0.1:8079/health',timeout=1);break
            except Exception:time.sleep(.25)
        else:raise RuntimeError('isolated server readiness timed out')
        run([NODE,SCRIPTS/'browser.cjs'],'browser.log')
        run([PYTHON,SCRIPTS/'check-data.py'],'data-check.log')
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill();server.wait()
print('Build, browser/API and SQL acceptance passed. Evidence:',OUT)
