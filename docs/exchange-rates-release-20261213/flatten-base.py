"""Flatten an immutable IMAGE through a new offline container, preserving image config.
Never export a running production container or its environment/data volumes.
"""
import hashlib,json,subprocess,sys,os,shutil
from pathlib import Path
old_name,target,manifest_path=sys.argv[1:]
old=json.loads(subprocess.check_output(['docker','image','inspect',old_name]))[0]
expected=json.loads(Path(manifest_path).read_text())
root_dir=subprocess.check_output(['docker','info','--format','{{.DockerRootDir}}'],text=True).strip()
assert shutil.disk_usage(root_dir).free > old['Size']*2,'Insufficient free Docker disk for safe flattening'
cfg=old['Config'];assert not cfg.get('Healthcheck'),'Unexpected image healthcheck; review before flattening'
def semantic(image):
 c=image['Config'];return {'os':image['Os'],'architecture':image['Architecture'],'env':sorted(c.get('Env') or []),'cmd':c.get('Cmd') or None,'entrypoint':c.get('Entrypoint') or None,'workdir':c.get('WorkingDir') or '','user':c.get('User') or '','ports':c.get('ExposedPorts') or {},'volumes':c.get('Volumes') or {},'labels':c.get('Labels') or {},'stop_signal':c.get('StopSignal') or ''}
changes=[]
for entry in cfg.get('Env') or []:
 key,value=entry.split('=',1);assert '\n' not in value and '\r' not in value
 changes+=['--change','ENV '+key+'='+json.dumps(value)]
for key,instruction in [('Cmd','CMD'),('Entrypoint','ENTRYPOINT')]:
 if cfg.get(key):changes+=['--change',instruction+' '+json.dumps(cfg[key])]
for key,instruction in [('WorkingDir','WORKDIR'),('User','USER'),('StopSignal','STOPSIGNAL')]:
 if cfg.get(key):changes+=['--change',instruction+' '+cfg[key]]
for port in cfg.get('ExposedPorts') or {}:changes+=['--change','EXPOSE '+port]
if cfg.get('Volumes'):changes+=['--change','VOLUME '+json.dumps(list(cfg['Volumes']))]
for key,value in (cfg.get('Labels') or {}).items():changes+=['--change','LABEL '+key+'='+json.dumps(value)]
container=subprocess.check_output(['docker','create','--network','none','--name','exchange-rate-flatten-'+str(os.getpid()),'--entrypoint','/bin/true',old['Id']],text=True).strip()
try:
 export=subprocess.Popen(['docker','export',container],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 imported=subprocess.run(['docker','import',*changes,'-',target],stdin=export.stdout,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
 export.stdout.close();export.communicate()
 if imported.returncode or export.returncode:raise RuntimeError('Image flatten failed; production containers were not touched')
finally:subprocess.run(['docker','rm','-v',container],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
new=json.loads(subprocess.check_output(['docker','image','inspect',target]))[0]
assert semantic(old)==semantic(new),'Flattened image configuration differs'
script="import hashlib,json;from pathlib import Path;print(json.dumps({str(p.relative_to('/app')):hashlib.sha256(p.read_bytes()).hexdigest() for p in Path('/app/app').rglob('*.py')}))"
actual=json.loads(subprocess.check_output(['docker','run','--rm','--network','none',target,'python','-c',script],text=True))
assert actual==expected,'Flattened Python sources differ from tested production baseline'
print(json.dumps({'base':old['Id'],'flattened':new['Id'],'old_layers':len(old['RootFS']['Layers']),'new_layers':len(new['RootFS']['Layers']),'config_equal':True,'python_modules_equal':len(actual),'used_offline_image_container':True}))
