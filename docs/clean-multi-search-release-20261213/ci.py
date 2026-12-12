"""Full exact-runtime baseline/candidate regression, each shard in its own DB."""
import os,sys,subprocess,json,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);MODE=sys.argv[1]
BACKEND=OUT/('test-'+MODE)/'backend';BASE=OUT/'test-baseline/backend';files=sorted(BASE.joinpath('tests').rglob('test_*.py'))
shards=[[],[]];weights=[0,0]
for file in sorted(files,key=lambda p:p.stat().st_size,reverse=True):
 index=weights.index(min(weights));shards[index].append(str(file.relative_to(BASE)));weights[index]+=file.stat().st_size
if MODE=='candidate':shards[0].append('tests/test_review_multi_search.py')
(OUT/f'{MODE}-shards.json').write_text(json.dumps(shards,indent=2))
def run(index):
 name=f'{MODE}-full-{index+1}'
 with (OUT/(name+'.log')).open('w') as log:
  result=subprocess.run([sys.executable,str(ROOT/'docs/exchange-rates-acceptance-20261212/run-tests.py'),*sorted(shards[index])],env={**os.environ,'QA_BACKEND':str(BACKEND),'QA_OUTPUT_DIR':str(OUT),'QA_TEST_NAME':name,'PYTHONHASHSEED':'0'},stdout=log,stderr=subprocess.STDOUT)
 return {'shard':index+1,'exit':result.returncode,'files':len(shards[index])}
with ThreadPoolExecutor(max_workers=2) as pool:result=list(pool.map(run,range(2)))
combined=ET.Element('testsuites')
for index in range(2):
 for suite in ET.parse(OUT/f'{MODE}-full-{index+1}.xml').getroot():combined.append(suite)
ET.ElementTree(combined).write(OUT/f'{MODE}-full.xml',encoding='utf-8',xml_declaration=True)
summary={'processes':result,'files':sum(map(len,shards))};(OUT/f'{MODE}-full-summary.json').write_text(json.dumps(summary,indent=2));print(summary)
sys.exit(1 if any(r['exit'] for r in result) else 0)
