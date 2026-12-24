"""Run the current build against disposable, loopback-only application instances."""
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'outputs/export-history-20261224'
OUT.mkdir(exist_ok=True, parents=True)
DIST = OUT / 'dist'
PYTHON = ROOT / 'backend/.venv/bin/python'
NODE = os.environ.get('QA_NODE', 'node')


def run(args, log, env, cwd=ROOT):
    with log.open('w') as stream:
        subprocess.run(args, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT, check=True)


def suite(name, port):
    folder = OUT / name
    folder.mkdir(exist_ok=True)
    env = dict(os.environ, QA_SOURCE_ROOT=str(ROOT), QA_OUTPUT_DIR=str(folder), QA_DIST=str(DIST),
               QA_PORT=str(port), QA_REUSE_BUILD='1', QA_NODE=NODE)
    if name == 'completion':
        script = HERE.parent / 'export-completion-acceptance-20261213/rerun.py'
        subprocess.run([PYTHON, script], env=env, check=True)
        return
    if name == 'dispatch':
        # The earlier independent permission suite hardcodes its evidence and build paths.
        # Stage copies with only those paths changed to avoid touching prior evidence.
        source = HERE.parent / 'dispatch-export-permissions-acceptance-20261210'
        for filename in ['server.py', 'browser.cjs', 'check-data.py']:
            text = (source / filename).read_text().replace('outputs/dispatch-export-permissions-20261210',
                                                          'outputs/export-history-20261224/dispatch')
            text = text.replace('Path(__file__).resolve().parents[2]', 'Path(' + repr(str(ROOT)) + ')')
            text = text.replace("path.resolve(__dirname,'../..')", repr(str(ROOT)))
            text = text.replace('DIST = OUT / "frontend-dist"', 'DIST = OUT.parent / "dist"')
            (folder / filename).write_text(text)
        server, browser, verify = [folder / f for f in ['server.py', 'browser.cjs', 'check-data.py']]
    else:
        server = HERE.parent / 'export-completion-acceptance-20261213/server.py'
        browser, verify = HERE / 'browser.cjs', HERE / 'check.py'
    with (folder / 'server.log').open('w') as stream:
        process = subprocess.Popen([PYTHON, server], env=env, cwd=ROOT, stdout=stream, stderr=subprocess.STDOUT)
        try:
            for _ in range(180):
                if process.poll() is not None:
                    raise RuntimeError('See server.log')
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=1).close()
                    break
                except OSError:
                    time.sleep(.25)
            else:
                raise RuntimeError('Server timeout')
            if name == 'history':
                run([PYTHON, HERE / 'seed.py'], folder / 'seed.log', env)
            run([NODE, browser], folder / 'browser.log', env)
            run([PYTHON, verify], folder / 'check.log', env)
        finally:
            process.terminate()
            process.wait(timeout=20)
    print(name, 'passed')


if __name__ == '__main__':
    requested = sys.argv[1:] or ['build', 'history', 'completion', 'dispatch']
    if 'build' in requested:
        run([NODE, 'node_modules/typescript/bin/tsc', '--noEmit'], OUT / 'typecheck.log', os.environ, ROOT / 'frontend')
        run([NODE, 'node_modules/vite/bin/vite.js', 'build', '--outDir', DIST], OUT / 'build.log', os.environ, ROOT / 'frontend')
    for i, name in enumerate(['history', 'completion', 'dispatch']):
        if name in requested:
            suite(name, 8365 + i)
