import json,hashlib,sys,subprocess
from pathlib import Path
release=Path(sys.argv[1]);source=release/'source'
read=lambda n:json.loads((release/n).read_text())
meta=read('release-meta.json');assert subprocess.check_output(['git','rev-parse','HEAD'],cwd=source,text=True).strip()==meta['revision']
for name,digest in read('source-manifest.json').items():assert hashlib.sha256((source/name).read_bytes()).hexdigest()==digest,name
comparison=read('test-comparison.json');assert not comparison['new_failures'] and not comparison['changed_reasons']
front=read('frontend-results.json');assert not front['failed'] and front['files']>=104
browser=read('isolated-results.json');assert len(browser['checks'])==24 and all(c['status']=='passed' for c in browser['checks']);assert not browser['pageErrors'] and not browser['serverErrors']
data=read('isolated-data.json');assert data['status']=='passed' and data['newSeriesAndBrandSQL']=='passed'
print('Committed source, complete test comparison, UI and SQL evidence verified')
