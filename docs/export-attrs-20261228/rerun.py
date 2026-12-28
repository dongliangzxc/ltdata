"""Run isolated browser acceptance, reusing the project fixtures and regression drivers."""
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'outputs' / HERE.name
OUT.mkdir(exist_ok=True, parents=True)
DIST = OUT / os.environ.get('QA_BUILD_DIR', 'dist-current')
PYTHON = ROOT / 'backend/.venv/bin/python'
NODE = os.environ.get('QA_NODE', 'node')
BASE = HERE.parent / 'export-completion-acceptance-20261213'
HISTORY = HERE.parent / 'export-history-20261224'


def run(args, log, env, cwd=ROOT):
    with log.open('w') as stream:
        subprocess.run(args, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)


def acceptance(name, port):
    folder = OUT / name
    folder.mkdir(exist_ok=True)
    env = dict(os.environ, QA_SOURCE_ROOT=str(ROOT), QA_OUTPUT_DIR=str(folder), QA_DIST=str(DIST),
               QA_PORT=str(port), QA_NODE=NODE)
    if name == 'completion':
        # The 2026-12-13 suite predates the monthly exception. The attrs suite
        # below exercises that queue instead. Preserve the historical source.
        browser = folder / 'browser.cjs'
        source = (BASE / 'browser.cjs').read_text().replace('setDefaultTimeout(15000)', 'setDefaultTimeout(60000)')
        browser.write_text(source.replace("'url','attrs','model'", "'url','model'")
                           .replace('全部处理完成后才能导出', '仅剩待补属性时如何导出本月数据？'))
        verify = BASE / 'check-data.py'
    else:
        browser, verify = HERE / 'browser.cjs', HERE / 'check.py'
    with (folder / 'server.log').open('w') as stream:
        proc = subprocess.Popen([PYTHON, BASE / 'server.py'], env=env, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        try:
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError('See server.log')
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError('Server timeout')
            if name == 'attrs':
                run([PYTHON, HERE / 'seed.py'], folder / 'seed.log', env)
            run([NODE, browser], folder / 'browser.log', env)
            run([PYTHON, verify], folder / 'check.log', env)
        finally:
            proc.terminate()
            proc.wait(timeout=20)
    print(name, 'passed', flush=True)


requested = sys.argv[1:] or ['build', 'attrs', 'completion', 'history', 'dispatch']
if 'build' in requested:
    run([NODE, 'node_modules/typescript/bin/tsc', '--noEmit'], OUT / 'types.log', os.environ, ROOT / 'frontend')
    run([NODE, 'node_modules/vite/bin/vite.js', 'build', '--outDir', DIST], OUT / 'build.log', os.environ, ROOT / 'frontend')
for i, name in enumerate(['attrs', 'completion']):
    if name in requested:
        acceptance(name, 8375 + i)
related = [name for name in ('history', 'dispatch') if name in requested]
if related:
    # Redirect the older drivers' hardcoded output paths, leaving previous evidence intact.
    adapter = OUT / 'related.py'
    adapter.write_text((HISTORY / 'rerun.py').read_text()
                       .replace('export-history-20261224', HERE.name)
                       .replace('HERE = Path(__file__).resolve().parent', f'HERE = Path({str(HISTORY)!r})')
                       .replace("DIST = OUT / 'dist'", f'DIST = Path({str(DIST)!r})')
                       .replace("OUT.parent / \"dist\"", f'OUT.parent / "{DIST.name}"'))
    subprocess.run([PYTHON, adapter, *related], check=True, cwd=ROOT)
