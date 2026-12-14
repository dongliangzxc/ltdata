"""Start clean isolated apps, wait for readiness, run both real browser suites."""
import json, os, subprocess, sys, time
from pathlib import Path
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[2]
NODE=os.environ.get('QA_NODE','/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node')
DIST=Path(os.environ.get('QA_DIST',ROOT/'outputs/filtered-actions-20261214/dist'))
assert (DIST/'index.html').is_file(), 'Build frontend before browser acceptance'
for name,suite,checker in [
    ('filtered-actions-20261214','docs/filtered-actions-acceptance-20261214/browser.cjs','docs/filtered-actions-acceptance-20261214/check-data.py'),
    ('filtered-actions-related-20261214','docs/filtered-recovery-acceptance-20261214/browser.cjs','docs/filtered-recovery-acceptance-20261214/check-data.py'),
]:
    out=(Path(os.environ['QA_RELEASE_DIR'])/('isolated' if name=='filtered-actions-20261214' else 'related')) if os.environ.get('QA_RELEASE_DIR') else ROOT/'outputs'/name;out.mkdir(parents=True,exist_ok=True)
    (out/'environment.json').unlink(missing_ok=True)
    env={**os.environ,'QA_OUTPUT_DIR':str(out),'QA_DIST':str(DIST)}
    with (out/'server.log').open('w') as log:
        server=subprocess.Popen([sys.executable,str(ROOT/'docs/filtered-recovery-acceptance-20261214/server.py')],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
        try:
            for _ in range(200):
                if server.poll() is not None:raise RuntimeError('Isolated server exited; see server.log')
                try:
                    info=json.loads((out/'environment.json').read_text())
                    if urlopen(info['url']+'/health',timeout=1).status==200:break
                except (OSError,ValueError):pass
                time.sleep(.1)
            else:raise RuntimeError('Isolated server readiness timeout')
            for command,filename in [([NODE,str(ROOT/suite)],'browser.log'),([sys.executable,str(ROOT/checker)],'data-check.log')]:
                with (out/filename).open('w') as result:
                    subprocess.run(command,cwd=ROOT,env=env,stdout=result,stderr=subprocess.STDOUT,check=True)
                print(name,filename,'passed',flush=True)
        finally:
            server.terminate()
            try:server.wait(timeout=10)
            except subprocess.TimeoutExpired:server.kill();server.wait()
