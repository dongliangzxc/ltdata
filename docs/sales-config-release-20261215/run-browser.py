"""Run all 77 real-browser flows sequentially on fresh disposable databases."""
import os,sys,time,socket,json,subprocess
from pathlib import Path
from urllib.request import urlopen
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
NODE=os.environ.get('QA_NODE','/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node')
env={**os.environ,'QA_BACKEND':str(OUT/'test-candidate'),'QA_DIST':str(ROOT/'frontend/dist')}
def run(args,filename,*,extra=None,timeout=600):
    with (OUT/filename).open('w') as f:subprocess.run([str(x) for x in args],cwd=ROOT,env={**env,**(extra or {})},stdout=f,stderr=subprocess.STDOUT,check=True,timeout=timeout)
sales=OUT/'sales';sales.mkdir(exist_ok=True)
sales_env={**env,'QA_OUTPUT_DIR':str(sales)}
with (sales/'server.log').open('w') as log:
    p=subprocess.Popen([sys.executable,str(ROOT/'docs/sales-filter-acceptance-20261214/server.py')],cwd=ROOT,env=sales_env,stdout=log,stderr=subprocess.STDOUT)
    try:
        for _ in range(300):
            if p.poll() is not None:raise RuntimeError('sales server stopped')
            try:
                info=json.loads((sales/'environment.json').read_text())
                if urlopen(info['url']+'/health',timeout=1).status==200:break
            except (OSError,ValueError):pass
            time.sleep(.1)
        else:raise TimeoutError('sales server readiness timeout')
        run([NODE,ROOT/'docs/sales-filter-acceptance-20261214/browser.cjs'],'sales/browser.log',extra={'QA_OUTPUT_DIR':str(sales)})
        run([sys.executable,ROOT/'docs/sales-filter-acceptance-20261214/check-data.py'],'sales/check-data.log',extra={'QA_OUTPUT_DIR':str(sales)})
        print('sales: 10 browser flows and 32 SQL/file checks passed',flush=True)
    finally:
        p.terminate()
        try:p.wait(timeout=15)
        except subprocess.TimeoutExpired:p.kill();p.wait()
run([sys.executable,ROOT/'docs/filtered-reason-search-20261214/run-browser.py'],'related-browser-final.log')
print('reason/search/actions/recovery: 32 browser flows and data checks passed',flush=True)
run([sys.executable,ROOT/'docs/sales-config-release-20261215/run-position-review.py'],'review-final.log')
run([sys.executable,ROOT/'docs/sales-config-release-20261215/run-filtered-position.py'],'position-final.log')
print('position/review: 35 browser flows and data checks passed',flush=True)

run([sys.executable,ROOT/'docs/sales-amount-sort-acceptance-20261214/run-browser.py'],'amount-related.log',extra={'QA_OUTPUT_DIR':str(OUT/'amount-related')})
print('amount sorting: 9 related browser flows and SQL checks passed',flush=True)
