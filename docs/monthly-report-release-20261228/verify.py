"""Runtime and database checks for the monthly report release."""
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
if phase=="before":
    assert not s['queued']
    for key,ids in s['active'].items():
        assert set(ids)<=set({'DispatchRedispatchJob':[40],'DispatchBatch':[688,708,741]}.get(key,[])),(key,ids)
    assert s["revision"]=="attribute_checks_20261228" and s["rules"] and not any(s["reports"].values())
    assert s["runtime"]==meta["base_runtime"]
else:
    assert s["runtime"]==meta["runtime"]
    assert s["revision"]=="monthly_reports_20261228" and s["rules"] and all(s["reports"].values())
    assert s["cols"]=={"task_specs":"JSON","prev_task_specs":"JSON"}
    assert s["index"]==[["match_source","match_status","raw_data_id"]]
    old,new=load("config-before"),load("config-after")
    for key in old:
        assert new[key]["fingerprint"]==old[key]["fingerprint"],key
        assert new[key]["restarts"]==0 and new[key]["status"]=="running",key
    assert new["ltdata-backend-1"]["health"]=="healthy"
    assert new["ltdata-clean-worker-1"]["image"]==new["ltdata-backend-1"]["image"]
print(phase,s["revision"],"queue, configuration and runtime OK")
