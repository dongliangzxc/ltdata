"""Build current UI, start a fresh service and execute actual browser acceptance."""
import subprocess,os,time,json,urllib.request
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];HERE=Path(__file__).resolve().parent;OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/jan1-week-20261214')))
NODE=Path(os.environ.get('QA_NODE','/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node'))
PYTHON=Path(os.environ.get('QA_PYTHON',str(ROOT/'backend/.venv/bin/python')))
subprocess.run([str(PYTHON),str(HERE/'fixtures.py')],cwd=ROOT,check=True)
subprocess.run([str(NODE),'node_modules/typescript/bin/tsc','--noEmit'],cwd=ROOT/'frontend',check=True)
with (OUT/'build.log').open('w') as f:subprocess.run([str(NODE),'node_modules/vite/bin/vite.js','build','--outDir',str(OUT/'dist'),'--emptyOutDir'],cwd=ROOT/'frontend',check=True,stdout=f,stderr=subprocess.STDOUT)
old=(OUT/'environment.json').read_text() if (OUT/'environment.json').exists() else ''
with (OUT/'server-final.log').open('w') as f:
    server=subprocess.Popen([str(PYTHON),str(HERE/'server.py')],cwd=ROOT,stdout=f,stderr=subprocess.STDOUT)
    try:
        for _ in range(100):
            if server.poll() is not None:raise RuntimeError('service failed to start')
            info=OUT/'environment.json'
            if info.exists() and info.read_text()!=old:
                env=json.loads(info.read_text())
                try:
                    urllib.request.urlopen(env['url']+'/health',timeout=2);break
                except Exception:pass
            time.sleep(.2)
        else:raise RuntimeError('service readiness timeout')
        r=subprocess.run([str(NODE),str(HERE/'browser.cjs')],cwd=ROOT)
        if r.returncode == 0:
            subprocess.run([str(NODE),str(HERE/'links-browser.cjs')],cwd=ROOT,check=True)
            subprocess.run([str(PYTHON),str(HERE/'check-data.py')],cwd=ROOT,check=True)
        raise SystemExit(r.returncode)
    finally:
        server.terminate()
        try:server.wait(timeout=10)
        except subprocess.TimeoutExpired:server.kill()
