"""A Git archive from the fetched revision plus independently verified build output."""
import hashlib,json,sys,subprocess
from pathlib import Path
out=Path(sys.argv[1])
source=Path(__file__).resolve().parents[2]
def load(n):return json.loads((out/(n+'.json')).read_text())
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest()
meta=load('release-meta')
rev=meta['revision']
assert subprocess.check_output(['git','rev-parse',rev+'^{commit}'],text=True).strip()==rev
assert subprocess.check_output(['git','rev-parse',rev+'^'],text=True).strip()==meta['base_revision']
for name,expected in load('tested-files').items():
    assert digest(source/name)==expected,name
b=load('api-baseline-manifest')
a=load('api-candidate-manifest')
assert set(a)==set(b)
assert {k for k in b if b[k]!=a[k]}=={'app/api/match_api.py','app/api/rules_api.py','app/api/clean.py','app/services/review_search.py'}
assert all(digest(source/'backend'/k)==a[k] for k in a)
assert digest(out/'frontend-dist.tar.gz')==meta['frontend_sha256']
t=load('test-comparison')
assert not t['new_failures'] and not t['changed_reasons']
assert len((out/'frontend-results.log').read_text().splitlines())>=114 and all(x.startswith('PASS ') for x in (out/'frontend-results.log').read_text().splitlines())
assert 'tsc --noEmit exit 0' in (out/'typescript.log').read_text()
assert not t['removed'] and len(t['new_cases']) == 27
assert all(before=='failure' and after=='passed' for before,after in t['status_changes'].values())
assert load('acceptance') == {'browser':11, 'batch':1, 'filtered':17, 'brands':10, 'resize':11, 'related':9, 'position':18}
print('Verified API scope, frontend bundle and regression evidence')
