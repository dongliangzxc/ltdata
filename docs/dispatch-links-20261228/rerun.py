"""Use the existing real dispatch test app with fresh files and accounts."""
import argparse
import importlib.util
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
PY = ROOT / 'backend/.venv/bin/python'
SUITE = 'dispatch-coverage-acceptance-20261213'


def seed(db):
    db.execute("UPDATE users SET dispatch_export_categories='[]' WHERE username='coverage_limited'")
    db.execute("INSERT INTO categories(code,name,created_at) VALUES('empty','未分发品类',CURRENT_TIMESTAMP)")
    db.execute("""INSERT INTO users(username,name,hashed_password,is_active,is_admin,permissions,category_permissions,
                       dispatch_export_categories,created_at,updated_at)
                  SELECT 'coverage_empty','empty',hashed_password,1,0,permissions,'["empty"]','[]',created_at,updated_at
                  FROM users WHERE username='coverage_limited'""")
    db.execute("UPDATE raw_data SET item_url='https://shop.example/items/01', brand_std='旧品牌' WHERE week_of_month>0")
    for row_id, item_id, month, platform in db.execute(
        'SELECT id,item_id,month,lower(platform) FROM raw_data WHERE week_of_month=0'
    ).fetchall():
        if item_id in ('pending', 'direct-speaker'):
            url = 'https://shop.example/' + item_id
            brand, qty = ('新增', 7) if item_id == 'pending' else ('音箱品牌', 999)
        else:
            n = int(item_id.split('-')[-1]) + 1
            url = f'https://shop.example/items/{n:02d}'
            brand = ('Alpha' if n < 3 else 'Beta') if month == 202601 else '旧品牌'
            qty = (100 if platform == 'tmall' else 10) if month == 202601 else 5 * n
            if platform == 'jd' and month == 202512 and n == 3:
                qty = 0
            if platform == 'jd' and n == 4:
                url = 'javascript:void(0)'
        db.execute('UPDATE raw_data SET item_url=?,brand_std=?,sales_qty=? WHERE id=?', (url, brand, qty, row_id))
    file_id, batch_id = db.execute("SELECT file_id,id FROM dispatch_batches ORDER BY id LIMIT 1").fetchone()
    # Additional links for pagination, independent of the previous coverage fixtures.
    for i in range(11, 32):
        row = db.execute("""INSERT INTO raw_data(file_id,month,platform,item_id,item_url,item_name,brand_raw,sales_qty)
                            VALUES(?,202601,'douyin',?,?,?,?,?)""",
                         (file_id, f'qa-{i}', f'https://shop.example/extra/{i}', f'无线耳机 {i}', '星海', i))
        db.execute("INSERT INTO dispatch_items(batch_id,raw_data_id,category_code) VALUES(?,?,'headphone')",
                   (batch_id, row.lastrowid))
    db.commit()


def snapshot(db):
    return db.execute("""SELECT lower(platform),count(*),sum(sales_qty) FROM raw_data
        WHERE week_of_month=0 AND month=202601 AND trim(item_url)!='' AND id IN
        (SELECT raw_data_id FROM dispatch_items WHERE batch_id IN
         (SELECT max(id) FROM dispatch_batches WHERE status='done' GROUP BY file_id))
        GROUP BY lower(platform) ORDER BY 1""").fetchall()


def links(temp, preview=False):
    dest = OUT / 'links'
    dest.mkdir(parents=True, exist_ok=True)
    work = Path(temp) / 'links'
    scripts = work / 'docs' / SUITE
    scripts.mkdir(parents=True)
    shutil.copyfile(ROOT / 'docs' / SUITE / 'server.py', scripts / 'server.py')
    (work / 'backend').symlink_to(ROOT / 'backend')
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
                seed(db)
                if preview:
                    print(f"浏览器入口 {info['url']}/dispatch  临时账号 coverage_admin  密码 LocalAudit123!  按 Ctrl+C 关闭", flush=True)
                    try:
                        server.wait()
                    except KeyboardInterrupt:
                        pass
                    return
                before = snapshot(db)
                assert before == [('douyin', 21, 441), ('jd', 5, 1039), ('tmall', 4, 400)]
                with (dest / 'browser.log').open('w') as output:
                    subprocess.run(['node', HERE / 'links.cjs', dest], cwd=work, env=env, check=True,
                                   timeout=480, stdout=output, stderr=subprocess.STDOUT)
                after = snapshot(db)
                assert after == [('douyin', 21, 441), ('jd', 6, 1046), ('tmall', 4, 400)]
                (dest / 'sql.json').write_text(json.dumps(dict(before=before, after=after), indent=2))
        finally:
            server.terminate()
            server.wait(timeout=15)
    print('links passed', flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', choices=['related', 'mixed', 'links', 'preview'])
    args = parser.parse_args()
    if os.environ.get('QA_REUSE_BUILD') != '1':
        subprocess.run(['bash', HERE / 'tests.sh'], check=True)
    with tempfile.TemporaryDirectory(prefix='dispatch-links-', dir='/private/tmp') as tmp:
        if args.case in (None, 'related', 'mixed'):
            spec = importlib.util.spec_from_file_location('months', HERE.parent / 'dispatch-month-20261228/rerun.py')
            months = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(months)
            # Wait for the period menu to close before reading the month menu.
            # The two selects share Ant Design's popup class during the transition.
            script = (months.HERE / 'months.cjs').read_text().replace(
                "await month.locator('.ant-select-selector').click()",
                "await dropdown.waitFor({state: 'hidden'}); await month.locator('.ant-select-selector').click()",
                ).replace("await items.first().waitFor()", """
    await items.nth(4).waitFor()
    await dropdown.evaluate(el => Promise.all(el.getAnimations().map(a => a.finished.catch(() => {}))))
    await items.nth(4).waitFor()
    """).replace("await items.allTextContents()", "await items.nth(4).evaluate(el => Array.from(el.closest('.ant-select-dropdown').querySelectorAll('.ant-select-item-option-content'), n => n.textContent))")
            months.HERE = Path(tmp)
            (months.HERE / 'months.cjs').write_text(script)
            months.OUT = OUT / 'related'
            months.OUT.mkdir(exist_ok=True)
            for name in ('frontend-dist', '使用手册.md'):
                if not (months.OUT / name).exists():
                    (months.OUT / name).symlink_to(Path('..') / name)
            for case in (('mixed',) if args.case == 'mixed' else ('empty', 'mixed')):
                months.run_case(tmp, case)
        if args.case not in ('related', 'mixed'):
            links(tmp, preview=args.case == 'preview')
