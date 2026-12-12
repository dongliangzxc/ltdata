"""Full final-source regression in four independent databases; preserve every result."""
import os,sys,subprocess,json,hashlib
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/exchange-rates-20261212'));OUT.mkdir(parents=True,exist_ok=True);CODE=Path(__file__).parent
files=sorted((ROOT/'backend/tests').rglob('test_*.py'))
shards=[[] for _ in range(4)];weights=[0]*4
for file in sorted(files,key=lambda p:p.stat().st_size,reverse=True):
    index=weights.index(min(weights));shards[index].append(str(file.relative_to(ROOT/'backend')));weights[index]+=file.stat().st_size
sources={}
for folder in ['backend/app','backend/tests','backend/alembic/versions','frontend/src']:
    for file in (ROOT/folder).rglob('*'):
        if file.is_file() and file.suffix in {'.py','.ts','.tsx','.json','.mjs','.cjs'}:sources[str(file.relative_to(ROOT))]=hashlib.sha256(file.read_bytes()).hexdigest()
(OUT/'source-hashes.json').write_text(json.dumps(sources,ensure_ascii=False,indent=2))
(OUT/'final-full-shards.json').write_text(json.dumps(shards,ensure_ascii=False,indent=2))
def run(index):
    name=f'backend-final-full-{index+1}'
    with (OUT/(name+'.log')).open('w') as log:
        result=subprocess.run([sys.executable,str(CODE/'run-tests.py'),*sorted(shards[index])],env={**os.environ,'QA_TEST_NAME':name},stdout=log,stderr=subprocess.STDOUT)
    return {'shard':index+1,'exit':result.returncode,'files':len(shards[index])}
with ThreadPoolExecutor(max_workers=4) as pool:results=list(pool.map(run,range(4)))
combined=ET.Element('testsuites')
for index in range(4):
    file=OUT/f'backend-final-full-{index+1}.xml'
    if not file.exists():raise RuntimeError(f'Missing {file}')
    for suite in ET.parse(file).getroot():combined.append(suite)
ET.ElementTree(combined).write(OUT/'backend-final-full.xml',encoding='utf-8',xml_declaration=True)
changed=[name for name,digest in sources.items() if not (ROOT/name).exists() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
summary={'processes':results,'files':len(files),'source_changed_during_run':changed}
(OUT/'final-full-result.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2));print(summary)

sys.exit(1 if changed or any(item['exit'] for item in results) else 0)
