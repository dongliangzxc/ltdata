"""Fetch every public build asset with bounded TLS retries and exact hashes."""
import json,hashlib,subprocess,os
from pathlib import Path
OUT=Path(os.environ['QA_RELEASE_DIR'])
expected=json.loads((OUT/'frontend-manifest.json').read_text())
revision=json.loads((OUT/'release-meta.json').read_text())['revision'][:7]
actual={}
for name,digest in expected.items():
    url='https://data.runtotech.com/'+name+'?release='+revision
    content=subprocess.check_output(['curl','--fail','--silent','--show-error','--location','--retry','3','--retry-delay','1','--connect-timeout','20','--max-time','60','--header','Cache-Control: no-cache',url])
    actual[name]=hashlib.sha256(content).hexdigest()
assert actual==expected,{name:{'expected':expected[name],'actual':actual.get(name)} for name in expected if actual.get(name)!=expected[name]}
(OUT/'public-assets.json').write_text(json.dumps({'matched':len(actual),'hashes':actual},indent=2))
print('All',len(actual),'public assets match the tested build')
