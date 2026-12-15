"""Serialize Chrome acceptance to avoid competing browser startup resources."""
from pathlib import Path
import os,sys,subprocess,time
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);env={**os.environ,'QA_DIST':str(ROOT/'frontend/dist')}
for _ in range(1200):
 text=(OUT/'position.log').read_text() if (OUT/'position.log').exists() else ''
 if 'Filtered acceptance passed:' in text:break
 if 'Traceback' in text:raise RuntimeError('Position suite failed; inspect position.log')
 time.sleep(.25)
else:raise RuntimeError('Position suite readiness timeout')
print('Position suites passed',flush=True)
for script,log,extra in [('docs/sales-amount-sort-acceptance-20261214/run-browser.py','isolated.log',{'QA_OUTPUT_DIR':str(OUT/'isolated')}),('docs/filtered-reason-search-20261214/run-browser.py','related-browser.log',{'QA_SUITES':'top-search,related-actions,related-recovery'})]:
 with (OUT/log).open('w') as f:subprocess.run([sys.executable,str(ROOT/script)],cwd=ROOT,env={**env,**extra},stdout=f,stderr=subprocess.STDOUT,check=True)
 print(script,'passed',flush=True)
