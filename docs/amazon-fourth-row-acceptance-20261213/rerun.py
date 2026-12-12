"""Run the real pages/APIs against disposable databases and the original file."""
import os
import shutil
import hashlib
import json
import subprocess
import time
import urllib.request
from pathlib import Path

CODE = Path(__file__).resolve().parent
ROOT = CODE.parents[1]
OUT = Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT / 'outputs/amazon-fourth-row-20261213')))
OUT.mkdir(parents=True, exist_ok=True)
NODE = Path(os.environ.get('QA_NODE', '/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node'))
PYTHON = ROOT / 'backend/.venv/bin/python'
sample = Path(os.environ.get('AMAZON_SAMPLE', str(OUT / 'original.xlsx')))
if not sample.is_file():
    raise FileNotFoundError('Set AMAZON_SAMPLE to the original product dashboard XLSX')
if sample.resolve() != (OUT / 'original.xlsx').resolve():
    shutil.copyfile(sample, OUT / 'original.xlsx')
if os.environ.get('QA_SKIP_BUILD') == '1':
    manifest = json.loads(Path(os.environ['QA_BUILD_MANIFEST']).read_text())
    for name, digest in manifest.items():
        assert hashlib.sha256((ROOT / 'frontend/dist' / name).read_bytes()).hexdigest() == digest, name
    for name, digest in json.loads(Path(os.environ['QA_INPUT_MANIFEST']).read_text()).items():
        assert hashlib.sha256((ROOT / name).read_bytes()).hexdigest() == digest, name
else:
    subprocess.run([str(NODE), 'node_modules/typescript/bin/tsc', '--noEmit'], cwd=ROOT / 'frontend', check=True)
    subprocess.run([str(NODE), 'node_modules/vite/bin/vite.js', 'build'], cwd=ROOT / 'frontend', check=True)
subprocess.run([str(PYTHON), str(CODE / 'fixtures.py')], cwd=ROOT, check=True)
with (OUT / 'server.log').open('w') as log:
    server = subprocess.Popen([str(PYTHON), str(CODE / 'server.py')], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
    try:
        for _ in range(600):
            if server.poll() is not None:
                raise RuntimeError('Server failed; stop an existing 8067 preview first')
            try:
                urllib.request.urlopen('http://127.0.0.1:8067/health', timeout=1)
                break
            except OSError:
                time.sleep(.2)
        else:
            raise TimeoutError('Server not ready')
        env = {key: value for key, value in os.environ.items() if key != 'QA_START'}
        subprocess.run([str(NODE), str(CODE / 'browser.cjs')], cwd=ROOT, env=env, check=True)
        subprocess.run([str(PYTHON), str(CODE / 'check-data.py')], cwd=ROOT, check=True)
    finally:
        server.terminate()
        server.wait(timeout=10)
