"""Temporary write gate for this migration; preserve original nginx bytes in-place."""
from pathlib import Path
import sys,json,hashlib,subprocess,time
release=Path('/tmp/luotu-jan1-week-release-20261215');path=Path('/root/luotu/ltdata/nginx/default.conf');backup=release/'nginx-original.conf';mode=sys.argv[1]
marker='# JAN1_SCHEMA_UPGRADE_WRITE_GATE\n'
def worker_ids():
    output=subprocess.check_output(['docker','top','ltdata-frontend-1','-eo','pid,args'],text=True)
    return {line.strip().split(None,1)[0] for line in output.splitlines() if 'nginx: worker process' in line}
old_workers=worker_ids() if mode=='enable' else set()
if mode=='enable':
    current=path.read_bytes();assert marker.encode() not in current
    backup.write_bytes(current);backup.chmod(0o600)
    content=current.decode();assert content.count('server {')==1
    gate=marker+'    if ($request_method !~ ^(GET|HEAD|OPTIONS)$) { return 503; }\n'
    content=content.replace('server {\n','server {\n    '+gate,1)
    with path.open('wb') as f:f.write(content.encode())
elif mode=='disable':
    if not backup.exists():raise SystemExit(0)
    current=path.read_bytes();original=backup.read_bytes()
    assert marker.encode() in current or current==original,'Refusing to overwrite another configuration change'
    with path.open('wb') as f:f.write(original)
else:raise ValueError(mode)
subprocess.run(['docker','exec','ltdata-frontend-1','nginx','-t'],check=True)
subprocess.run(['docker','exec','ltdata-frontend-1','nginx','-s','reload'],check=True)
print(json.dumps({'mode':mode,'original_sha256':hashlib.sha256(backup.read_bytes()).hexdigest(),'current_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}))

if mode=='enable':
    for _ in range(180):
        if not old_workers.intersection(worker_ids()):break
        time.sleep(1)
    else:raise RuntimeError('Existing nginx requests did not drain; migration aborted')
    print('Old request workers drained; only GET/HEAD/OPTIONS admitted',flush=True)
