"""Serve one disposable review database and run browser and workbook assertions."""
import json, secrets
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.request import urlopen

here = Path(__file__).resolve().parent
root = here.parents[1]
evidence = Path(os.environ.get('QA_OUTPUT_DIR', root / 'outputs/model-review-export-20261220'))
out = evidence / 'browser'
out.mkdir(parents=True, exist_ok=True)
env = dict(os.environ, QA_PASSWORD=secrets.token_hex(12), QA_OUTPUT_DIR=str(out), QA_DIST=str(evidence / 'dist'))

node = env.get('QA_NODE', 'node')
with (out / 'server.log').open('w') as log:
    server = subprocess.Popen([sys.executable, here / 'server.py'], env=env, cwd=root,
                              stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(3600):
            if server.poll() is not None:
                raise RuntimeError('Check server.log')
            try:
                info = json.loads((out / 'environment.json').read_text())
                if info['pid'] == server.pid and urlopen(info['url'] + '/health', timeout=1).status == 200:
                    break
            except (OSError, ValueError):
                pass
            time.sleep(.15)
        else:
            raise RuntimeError('Server timeout')
        for _ in range(900):
            if (evidence / 'dist/index.html').is_file():
                break
            time.sleep(1)
        else:
            raise RuntimeError("Build the frontend first")
        suite = here
        for cmd, name in [([node, suite/'browser.cjs'], 'browser'), ([sys.executable, suite/'check-data.py'], 'data')]:
            with (out / (name + '.log')).open('w') as output:
                subprocess.run(cmd, env=env, cwd=root, check=True, stdout=output, stderr=subprocess.STDOUT)
    finally:
        server.terminate()
        server.wait(timeout=60)
