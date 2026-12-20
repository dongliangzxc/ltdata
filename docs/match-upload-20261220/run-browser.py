"""Run after building the production bundle. Requires playwright, chromium and backend deps."""
import os, sys, shutil, subprocess, time, tempfile
from pathlib import Path
from urllib.request import urlopen

scripts = Path(__file__).resolve().parent
project = scripts.parents[1]
backend = project / 'backend'
dist = Path(sys.argv[1]).resolve() / 'dist'
assert (dist / 'index.html').exists()
output = Path(sys.argv[1]).resolve()
(output / 'evidence').mkdir(parents=True, exist_ok=True)
for f in ['browser_acceptance.py', 'mixed_browser.py']:
    if (output / f).resolve() != scripts / f:
        shutil.copy(scripts / f, output / f)
runtime = Path(tempfile.mkdtemp(dir='/tmp', prefix='luotu-sales-qa-'))
env = dict(os.environ, QA_SOURCE=str(project), PYTHONPATH=str(backend)+os.pathsep+os.environ.get('PYTHONPATH',''),
           DATABASE_URL=f'sqlite:///{runtime}/qa.db', ANALYTICS_DATABASE_URL=f'sqlite:///{runtime}/analytics.db',
           UPLOAD_DIR=str(runtime/'uploads'), EXPORT_DIR=str(runtime/'exports'),
           LLM_ENABLED='false', CLEAN_BACKGROUND_ENABLED='false')
services = []
try:
    subprocess.run([sys.executable,scripts/'prepare_isolated_db.py'],env=env,cwd=backend,check=True)
    for args, cwd, url in [
        (['-m','uvicorn','app.main:app','--host','127.0.0.1','--port','8765'],backend,'http://127.0.0.1:8765/health'),
        ([scripts/'spa_proxy_server.py'],dist,'http://127.0.0.1:5178/')
    ]:
        service = subprocess.Popen([sys.executable,*args],env=env,cwd=cwd)
        services.append(service)
        for _ in range(600):
            time.sleep(.2)
            assert service.poll() is None
            try:
                with urlopen(url,timeout=2) as response:
                    if response.status == 200:
                        break
            except OSError:
                pass
        else:
            raise TimeoutError(url)
    for f in ['browser_acceptance.py','mixed_browser.py']:
        subprocess.run([sys.executable,output/f],env=env,cwd=output,check=True)
finally:
    for service in reversed(services):
        service.terminate()
        service.wait(timeout=10)
    shutil.rmtree(runtime)
