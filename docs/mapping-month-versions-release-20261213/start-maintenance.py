"""Use inherited DB settings only in memory; no formal data volumes mounted."""
import os,sys,json,subprocess
from pathlib import Path
folder=Path(sys.argv[1]);nonce=sys.argv[2];c=json.loads(subprocess.check_output(['docker','inspect','ltdata-backend-1']))[0]
env={**os.environ,**dict(item.split('=',1) for item in c['Config']['Env'])}
network=next(name for name in c['NetworkSettings']['Networks'] if name=='ltdata_default')
cmd=['docker','run','--rm','-d','--name','mapping-versions-maintenance','--network',network,'--memory','256m','-e','PYTHONPATH=/app','-e','DATABASE_URL','-e','ANALYTICS_DATABASE_URL','-e','UPLOAD_DIR=/tmp/mapping-uploads','-e','EXPORT_DIR=/tmp/mapping-exports','-e','LLM_ENABLED=false','-e','TRANSLATION_ENABLED=false','-v',str(folder)+':/qa',c['Image'],'python','/qa/checkout/docs/mapping-month-versions-release-20261213/hold-clean-lock.py','/qa',nonce]
identifier=subprocess.check_output(cmd,env=env,text=True).strip();(folder/'maintenance-container.txt').write_text(identifier+'\n');print('Started bounded clean-execution lock holder without formal volumes')
