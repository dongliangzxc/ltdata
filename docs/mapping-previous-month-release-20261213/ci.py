"""Two complete independent shards for the exact baseline/candidate source tree."""
import os,sys,subprocess,json,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as E
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);mode=sys.argv[1]
backend=OUT/('test-'+mode)/'backend';files=sorted((backend/'tests').rglob('test_*.py'));shards=[[],[]];weights=[0,0]
for f in files:
 name=str(f.relative_to(backend));i=int(hashlib.sha256(name.encode()).hexdigest(),16)%2;shards[i].append(name);weights[i]+=f.stat().st_size
assert len(files)>100,'Incomplete frozen test source'
(OUT/(mode+'-shards.json')).write_text(json.dumps(shards,indent=2))
def run(i):
 name=mode+'-full-'+str(i+1)
 with (OUT/(name+'.log')).open('w') as log:
  p=subprocess.run([sys.executable,str(ROOT/'docs/mapping-previous-month-acceptance-20261213/run-tests.py'),str(backend),str(OUT/(name+'.xml')),*sorted(shards[i])],stdout=log,stderr=subprocess.STDOUT,env={**os.environ,'PYTHONHASHSEED':'0'})
 return {'shard':i+1,'exit':p.returncode,'files':len(shards[i])}
with ThreadPoolExecutor(max_workers=2) as pool:summary=list(pool.map(run,range(2)))
combined=E.Element('testsuites')
for i in range(2):
 for suite in E.parse(OUT/(mode+'-full-'+str(i+1)+'.xml')).getroot():combined.append(suite)
assert sum(1 for _ in combined.iter('testcase'))>1500,'Incomplete full test result'
E.ElementTree(combined).write(OUT/(mode+'-full.xml'),encoding='utf-8',xml_declaration=True)
print(summary)
