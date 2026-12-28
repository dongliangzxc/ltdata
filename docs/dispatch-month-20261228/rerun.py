"""Run the current build against disposable instances of the existing dispatch QA app."""
import argparse
import json
import os
from pathlib import Path
import shutil
import socket
import sqlite3
import subprocess
import tempfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OUT = ROOT / 'outputs' / HERE.name
SUITE = 'dispatch-coverage-acceptance-20261213'
PY = ROOT / 'backend/.venv/bin/python'


def run_case(temp, mode):
    dest = OUT / mode
    dest.mkdir(parents=True, exist_ok=True)
    # Keep the original acceptance suite and its evidence intact.
    work = Path(temp) / mode
    scripts = work / 'docs' / SUITE
    scripts.mkdir(parents=True)
    for file in ['server.py', 'browser.cjs', 'check-data.py']:
        shutil.copyfile(ROOT / 'docs' / SUITE / file, scripts / file)
    # YearWeekSelect now virtualizes three years. Search for the target before clicking.
    browser = scripts / 'browser.cjs'
    browser.write_text(browser.read_text().replace(
        "await c.locator('.ant-select-selector').click();",
        "await c.locator('.ant-select-selector').click();"
        "if (/^\\d{4}W/.test(text)) await c.locator('input').fill(text);",
    ).replace('setDefaultTimeout(12000)', 'setDefaultTimeout(30000)'))
    (work / 'backend').symlink_to(ROOT / 'backend')
    (work / 'docs/使用手册.md').symlink_to(OUT / '使用手册.md')
    (work / 'outputs').mkdir()
    (work / 'outputs/dispatch-coverage-20261213').symlink_to(dest)
    if not (dest / 'frontend-dist').exists():
        (dest / 'frontend-dist').symlink_to('../frontend-dist')
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, QA_PORT=str(port), TMPDIR=str(work))
    with (dest / 'server.log').open('w') as log:
        server = subprocess.Popen([PY, scripts / 'server.py'], cwd=work, env=env,
                                  stdout=log, stderr=subprocess.STDOUT)
        try:
            for _ in range(720):
                if server.poll() is not None:
                    raise RuntimeError(f'See {log.name}')
                try:
                    with urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=1):
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise TimeoutError('QA app did not start')
            info = json.loads((dest / 'environment.json').read_text())
            db_path = Path(info['runtime']) / 'main.db'
            assert db_path.resolve().is_relative_to(work.resolve()) and db_path.is_file()
            with sqlite3.connect(db_path) as db:
                if mode == 'empty':
                    db.execute('UPDATE raw_data SET month = NULL')
                for month in (209902, 202613):
                    db.execute('INSERT INTO raw_data(file_id,month,platform,item_id,week_of_month) VALUES(?,?,?,?,0)',
                               (info['ids']['current_file'], month, 'jd', f'old-{month}'))
                db.commit()
                def months():
                    return db.execute('SELECT month, COUNT(*) FROM raw_data GROUP BY month ORDER BY month DESC').fetchall()
                before = months()

                def run(args, name):
                    with (dest / name).open('w') as output:
                        subprocess.run(args, cwd=work, env=env, check=True, timeout=600,
                                       stdout=output, stderr=subprocess.STDOUT)
                run(['node', HERE / 'months.cjs', dest], 'months.log')
                assert before == months()
                (dest / 'raw-months.json').write_text(json.dumps(dict(before=before, after=months()), indent=2))
                if mode == 'mixed':
                    run(['node', scripts / 'browser.cjs'], 'browser.log')
                    run([PY, scripts / 'check-data.py'], 'data-check.log')
        finally:
            server.terminate()
            server.wait(timeout=15)
    print(mode, 'passed', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', choices=['empty', 'mixed'])
    args = parser.parse_args()
    if os.environ.get('QA_REUSE_BUILD') != '1':
        subprocess.run(['bash', HERE / 'tests.sh'], check=True)
    with tempfile.TemporaryDirectory(prefix='coverage-months-') as tmp:
        for case in ([args.case] if args.case else ('empty', 'mixed')):
            run_case(tmp, case)
