"""Run the Git-shipped p93 from its tested API image, keeping DB secrets server-side."""
from pathlib import Path
import subprocess,json,tempfile,time
release=Path('/tmp/luotu-jan1-week-release-20261215');images=json.loads((release/'candidate-images.json').read_text());meta=json.loads((release/'release-meta.json').read_text())
config=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
assert config['Image']==meta['base_api']
started=time.time()
with tempfile.NamedTemporaryFile(mode='w',prefix='luotu-jan1-migration-env-',dir='/tmp') as f:
    for value in config['Config']['Env']:
        assert '\n' not in value;f.write(value+'\n')
    f.flush()
    result=subprocess.run(['docker','run','--rm','--network','ltdata_default','--env-file',f.name,'--entrypoint','alembic',images['api'],'upgrade','p93a1b2c3d4e5'])
report={'exit':result.returncode,'seconds':round(time.time()-started,2),'target':'p93a1b2c3d4e5'}
(release/'migration-result.json').write_text(json.dumps(report,indent=2));print(json.dumps(report));raise SystemExit(result.returncode)
