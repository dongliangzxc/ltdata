"""Hold the existing clean execution lock across the brief rollout window."""
import sys,time,json,hashlib
from pathlib import Path
from sqlalchemy import text
from app.models.database import engine
folder=Path(sys.argv[1]);nonce=sys.argv[2]
key='ltdata:clean:'+hashlib.sha256((engine.url.database or '').encode()).hexdigest()[:24]
with engine.connect() as c:
 assert c.execute(text('SELECT GET_LOCK(:key,0)'),{'key':key}).scalar()==1,'Cleaning is active; no services stopped'
 c.commit()
 try:
  (folder/'lock-ready.json').write_text(json.dumps({'nonce':nonce,'acquired':True}))
  start=time.monotonic()
  while not (folder/'release-lock').exists():
   assert time.monotonic()-start<600,'Maintenance lock exceeded bounded rollout window'
   time.sleep(1)
 finally:
  c.execute(text('SELECT RELEASE_LOCK(:key)'),{'key':key});c.commit()
