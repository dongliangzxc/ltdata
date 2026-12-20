"""Check the isolated build and regression artefacts before allowing a release."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import zipfile

out = Path(os.environ['O'])
root = Path(__file__).resolve().parents[2]
os.chdir(root)
live = out / 'live'
browser = live / 'browser'
def write(name,data):
    (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2))
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

subprocess.run([sys.executable, Path(__file__).with_name('compare-full.py')], check=True)
res = json.loads((browser/'results.json').read_text())
assert not res.get('failure') and not res['errors'] and len(res['checks']) == 6
checks = json.loads((browser/'verification.json').read_text())
expected = {'all':5102,'filtered':5101,'one':5001,'partial':19,'processor':1}
assert {e['name']:e['count'] for e in res['downloads']}==expected
for name,count in expected.items():
    assert checks[name]['rows']==count and checks[name]['qty']==count*2
    assert zipfile.is_zipfile(browser/(name+'.xlsx'))
for account in ('admin_test','processor_test','denied_test'):
    assert zipfile.is_zipfile(browser/(account+'.zip'))
assert sha(Path('docs/使用手册.md'))==sha(browser/'manual.md')
assert 'tsc --noEmit exit 0' in (out/'typescript.log').read_text()
assert 'built in' in (out/'build.log').read_text()
passed=(live/'frontend-tests.log').read_text()
tests=list(Path('frontend/src').rglob('*.test.cjs'))
assert len(tests)>=115 and passed.strip().endswith(f'FILES={len(tests)} FAILED=[]')
assert all(str(t) in passed for t in tests)
(out/'frontend-results.log').write_text(passed)
write('acceptance.json',expected)
api={str(p.relative_to('backend')):sha(p) for p in Path('backend/app').rglob('*.py')}
base=json.loads((out/'preflight.json').read_text())['runtime_hashes']
assert set(api)-set(base)=={'app/services/model_review_export.py'} and not set(base)-set(api)
assert {k for k in base if api[k]!=base[k]}=={'app/api/model_review_api.py','app/services/model_review.py'}
write('api-candidate-manifest.json',api)
write('api-baseline-manifest.json',base)
files=subprocess.check_output(['git','ls-files','-z','backend','frontend','sql','sample_data','docs/使用手册.md']).decode().strip('\0').split('\0')
assert 'backend/tests/test_model_review_export.py' in files
assert all(sha(Path(k))==v for k,v in json.loads((out/'source-inputs.json').read_text()).items())
write('tested-inputs.json',{f:sha(Path(f)) for f in files})
print('Verified full results, build, workbook downloads, API scope, manual and source hashes.')
