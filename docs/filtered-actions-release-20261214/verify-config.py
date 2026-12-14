"""Hash service configuration without emitting secret environment values."""
import subprocess,hashlib,json,sys
result={}
for name in ['ltdata-backend-1','ltdata-clean-worker-1','ltdata-frontend-1']:
 d=json.loads(subprocess.check_output(['docker','inspect',name]))[0]
 config={'env':sorted(d['Config']['Env']),'mounts':sorted([(m['Type'],m['Source'],m['Destination'],m['RW']) for m in d['Mounts']]),'cmd':d['Config']['Cmd'],'entrypoint':d['Config']['Entrypoint'],'networks':sorted(d['NetworkSettings']['Networks'])}
 result[name]={'fingerprint':hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest(),'image':d['Image'],'id':d['Id'],'status':d['State']['Status'],'health':d['State'].get('Health',{}).get('Status'),'restarts':d['RestartCount'],'started_at':d['State']['StartedAt']}
print(json.dumps(result,indent=2))
