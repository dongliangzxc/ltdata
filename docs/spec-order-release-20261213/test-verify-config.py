"""Release guard must ignore mount order and reject actual configuration drift."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import runpy
import sys
import tempfile
from unittest.mock import patch

script=Path(__file__).with_name('verify-config.py')
env=['SAFE=fixture']
mounts=[{'Destination':'/app/uploads','Source':'/data/uploads'},{'Destination':'/app/exports','Source':'/data/exports'}]
base={'env_hash':hashlib.sha256(json.dumps(sorted(env)).encode()).hexdigest(),'mounts':mounts,'cmd':['server'],'entrypoint':None}
for label,change,accepted in [('mount-order',None,True),('environment','env',False),('mount-destination','mount',False),('command','cmd',False)]:
    with tempfile.TemporaryDirectory() as directory:
        p=Path(directory);(p/'config-before.json').write_text(json.dumps(base))
        current={'Config':{'Env':env.copy(),'Cmd':['server'],'Entrypoint':None},'Mounts':list(reversed(json.loads(json.dumps(mounts))))}
        if change=='env':current['Config']['Env']=['SAFE=changed']
        if change=='mount':current['Mounts'][0]['Source']='/changed'
        if change=='cmd':current['Config']['Cmd']=['other']
        with patch.object(sys,'argv',[str(script),str(p)]),patch('subprocess.check_output',return_value=json.dumps([current]).encode()),contextlib.redirect_stdout(io.StringIO()):
            try:runpy.run_path(str(script),run_name='__main__');passed=True
            except AssertionError:passed=False
        assert passed==accepted,label
        print('PASS',label)
