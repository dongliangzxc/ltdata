# coding: utf-8
"""Build, start fresh disposable service, run browser suites/SQL checks, stop it."""
from pathlib import Path
import os,socket,subprocess,time,urllib.request
ROOT=Path(__file__).resolve().parents[2];HERE=Path(__file__).resolve().parent;OUT=ROOT/'outputs/overseas-dispatch-20261210';OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node');PYTHON=str(ROOT/'backend/.venv/bin/python');port=int(os.environ.get('QA_PORT','8094'))
with socket.socket() as sock:
    if sock.connect_ex(('127.0.0.1',port))==0:raise RuntimeError(f'Port {port} is in use; stop only the previous QA server before rerunning.')
subprocess.run([NODE,'frontend/scripts/sync-manual.mjs'],cwd=ROOT,check=True)
for script,args,logname in [('typescript/bin/tsc',['--noEmit'],'typescript.log'),('vite/bin/vite.js',['build'],'build.log')]:
    with (OUT/logname).open('w') as log:subprocess.run([NODE,'node_modules/'+script,*args],cwd=ROOT/'frontend',stdout=log,stderr=subprocess.STDOUT,check=True)
with (OUT/'server.log').open('w') as log:
    server=subprocess.Popen([PYTHON,str(HERE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(120):
            if server.poll() is not None:raise RuntimeError('QA server stopped; see server.log')
            try:urllib.request.urlopen(f'http://127.0.0.1:{port}/health',timeout=1);break
            except OSError:time.sleep(.25)
        else:raise TimeoutError('QA server not ready')
        for script in ['browser','browser-related']:
            env={**os.environ};env.pop('QA_RESUME',None)
            with (OUT/(script+'.log')).open('w') as browserlog:subprocess.run([NODE,str(HERE/(script+'.cjs'))],cwd=ROOT,stdout=browserlog,stderr=subprocess.STDOUT,env=env,check=True)
        subprocess.run([PYTHON,str(HERE/'check-data.py')],cwd=ROOT,check=True)
    finally:server.terminate();server.wait(timeout=10)
