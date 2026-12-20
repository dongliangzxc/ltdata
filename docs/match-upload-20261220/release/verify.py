"""Runtime and database checks around the short migration window."""
import json,sys,hashlib
from pathlib import Path
release=Path(sys.argv[1])
phase=sys.argv[2]
def load(name):
    return json.loads((release/(name+'.json')).read_text())
meta=load('meta')
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
if phase=='source':
    for name,digest in meta['files'].items():
        assert sha(release/'source'/name)==digest,name
    assert sha(release/'frontend.tar.gz')==meta['bundle']
    assert {str(p.relative_to(release/'dist')):sha(p) for p in (release/'dist').rglob('*') if p.is_file()}==meta['frontend']
    print('Git archive and tested build verified')
    sys.exit(0)
s=load(phase)
assert not s['queued']
for key,ids in s['active'].items():
    assert set(ids)<=set({'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(key,[])),(key,ids)
if phase=='before':
    assert s['revision']=='p93a1b2c3d4e5' and s['column']==['decimal(7,4)','YES']
    assert s['runtime']==meta['base_runtime']
else:
    assert s['revision']=='sales_coeff_14_4' and s['column']==['decimal(14,4)','YES']
    assert s['runtime']==meta['runtime']
    assert s['signatures']==load('before')['signatures'],'coefficient signature mismatch'
    old=load('config-before')
    new=load('config-after')
    for key in old:
        assert new[key]['fingerprint']==old[key]['fingerprint'],key
        assert new[key]['restarts']==0 and new[key]['status']=='running',key
    assert old['ltdata-clean-worker-1']['id']==new['ltdata-clean-worker-1']['id']
    assert new['ltdata-backend-1']['health']=='healthy'
print(phase,s['revision'],s['column'],s['signatures'],'queue and runtime OK')
