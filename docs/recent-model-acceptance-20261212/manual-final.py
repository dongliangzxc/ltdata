"""Rebuild and verify the latest shared manual without replaying unchanged business cases."""
import os, subprocess, time, urllib.request, shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];CODE=Path(__file__).resolve().parent
BASE=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/recent-model-20261212'));OUT=BASE/'manual-final';SOURCE=BASE/'manual-final-source';DIST=BASE/'manual-final-dist'
OUT.mkdir(parents=True,exist_ok=True)
NODE=os.environ.get('QA_NODE','/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
def run(args,log,cwd=ROOT,env=None):
 with (OUT/log).open('w') as f:subprocess.run([str(a) for a in args],cwd=cwd,stdout=f,stderr=subprocess.STDOUT,check=True,env=env)
run([NODE,ROOT/'frontend/scripts/sync-manual.mjs','--check'],'sync-check.log')
if os.environ.get('QA_REUSE_BUILD')!='1':
 shutil.copytree(ROOT/'frontend',SOURCE/'frontend',ignore=shutil.ignore_patterns('node_modules','dist','.env','.env.local'),dirs_exist_ok=True)
 (SOURCE/'docs').mkdir(exist_ok=True);shutil.copy2(ROOT/'docs/使用手册.md',SOURCE/'docs/使用手册.md')
 if not (SOURCE/'frontend/node_modules').exists():(SOURCE/'frontend/node_modules').symlink_to(ROOT/'frontend/node_modules',target_is_directory=True)
 run([NODE,ROOT/'frontend/node_modules/vite/bin/vite.js','build','--outDir',DIST],'build.log',SOURCE/'frontend')
if not (DIST/'index.html').exists():raise RuntimeError('Missing manual build')
(OUT/'environment.json').unlink(missing_ok=True)
qa_env={**os.environ,'QA_OUTPUT_DIR':str(OUT),'QA_PORT':'18765','QA_DIST':str(DIST),'QA_MANUAL_EXPECTED':str(SOURCE/'docs/使用手册.md'),'QA_LIVE_MANUAL':str(ROOT/'docs/使用手册.md'),'QA_MANUAL_CONTENT':str(SOURCE/'frontend/src/pages/Manual/content.json'),'QA_LIVE_CONTENT':str(ROOT/'frontend/src/pages/Manual/content.json')}
with (OUT/'server.log').open('w') as log:
 server=subprocess.Popen([str(ROOT/'backend/.venv/bin/python'),str(CODE/'server.py')],cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,env=qa_env)
 try:
  for _ in range(360):
   if server.poll() is not None:raise RuntimeError('Manual server stopped')
   if (OUT/'environment.json').exists():
    try:urllib.request.urlopen('http://127.0.0.1:18765/health',timeout=1);break
    except Exception:pass
   time.sleep(.25)
  else:raise RuntimeError('Manual server timeout')
  run([NODE,CODE/'manual-final.cjs'],'browser.log',env=qa_env)
 finally:
  server.terminate()
  try:server.wait(timeout=10)
  except subprocess.TimeoutExpired:server.kill();server.wait()
print('Latest shared manual browser/download verification passed:',OUT)
