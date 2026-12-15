"""Keep the superseded manual mismatch and combine independently verified results."""
from pathlib import Path
import json,shutil
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/sales-amount-sort-20261214';B=OUT/'browser-verified';M=OUT/'browser-manual'
original=B/'core-results.json'
if not original.exists():shutil.copy2(B/'browser-results.json',original)
core=json.loads(original.read_text());manual=json.loads((M/'browser-results.json').read_text())
checks=[r for r in core['checks'] if r['name'].split(' ')[0]!='B08']
assert len(checks)==8 and all(r['status']=='passed' for r in checks)
assert len(manual['checks'])==1 and manual['checks'][0]['status']=='passed'
assert (M/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes()
combined={'checks':checks+manual['checks'],'pageErrors':core['pageErrors']+manual['pageErrors'],'serverErrors':core['serverErrors']+manual['serverErrors'],'provenance':{'core':'core-results.json','manualRetest':'manual-results.json','note':'The original B08 mismatch is retained in core-results.json; latest shared manual was rebuilt and independently retested.'}}
assert not combined['pageErrors'] and not combined['serverErrors']
(B/'browser-results.json').write_text(json.dumps(combined,ensure_ascii=False,indent=2))
shutil.copy2(M/'browser-results.json',B/'manual-results.json')
for name in ['downloaded-manual.md','10-manual.png']:shutil.copy2(M/name,B/name)
if (B/'trace-admin.zip').exists():shutil.copy2(B/'trace-admin.zip',B/'trace-core.zip')
shutil.copy2(M/'trace-admin.zip',B/'trace-manual.zip')
print('8 core flows + 1 latest-manual flow passed; original failure retained')
