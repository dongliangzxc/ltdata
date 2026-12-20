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
assert set(a)-set(b)=={'app/services/model_review_export.py'} and not set(b)-set(a)
assert {k for k in b if b[k]!=a[k]}=={'app/api/model_review_api.py','app/services/model_review.py'}
assert all(digest(source/'backend'/k)==a[k] for k in a)
assert digest(out/'frontend-dist.tar.gz')==meta['frontend_sha256']
t=load('test-comparison')
assert not t['new_failures'] and not t['changed_reasons']
assert (out/'frontend-results.log').read_text().strip().endswith('FAILED=[]')
assert 'tsc --noEmit exit 0' in (out/'typescript.log').read_text()
assert not t['removed'] and len(t['new_cases']) == 4 and not t['status_changes']
assert t['candidate']['failure']==72 and t['candidate']['error']==6
assert load('acceptance') == {'all':5102,'filtered':5101,'one':5001,'partial':19,'processor':1}
print('Verified model review API scope, frontend bundle and regression evidence')
