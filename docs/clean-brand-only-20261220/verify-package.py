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
assert {k for k in b if b[k]!=a[k]}=={'app/api/models_api.py'}
assert all(digest(source/'backend'/k)==a[k] for k in a)
assert digest(out/'frontend-dist.tar.gz')==meta['frontend_sha256']
t=load('test-comparison')
assert not t['new_failures'] and not t['changed_reasons']
assert (out/'frontend-tests.log').read_text().splitlines()[-1]=='FILES=115 FAILED=[]'
assert 'tsc --noEmit passed' in (out/'typescript.log').read_text()
assert not t['removed'] and len(t['new_cases']) == 3 and not t['status_changes']
assert load('acceptance') == {'browser':11,'brands':10,'resize':11}
print('Verified creation API scope, frontend bundle and regression evidence')
