"""Check baseline regressions, UI results, trace integrity and manual downloads."""
import json, os, re
from pathlib import Path
from zipfile import ZipFile
from xml.etree import ElementTree

root = Path(__file__).resolve().parents[2]
out = Path(os.environ['QA_OUTPUT_DIR'])
baseline = Path(os.environ.get('QA_BASELINE',out/'baseline'))
ui = Path(os.environ.get('QA_BROWSER_DIR',out))
source = ui/'source' if (ui/'source/docs/使用手册.md').exists() else root
manual = (source/'docs/使用手册.md').read_bytes()
title = '已匹配、已人工确认、已排除如何批量选择？'
def instructions(folder):
    content = json.loads((folder/'frontend/src/pages/Manual/content.json').read_text())
    return next(b['text'] for s in content['sections'] for b in s['blocks'] if b.get('title')==title)
assert instructions(root)==instructions(source)
for doc in [manual,(root/'docs/使用手册.md').read_bytes()]:
    assert instructions(root).encode() in doc and title.encode() in doc

def outcomes(folder):
    result = {}
    for case in ElementTree.parse(folder/'backend-tests.xml').findall('.//testcase'):
        name = case.get('classname')+'::'+case.get('name')
        status = next((k for k in ('error','failure','skipped') if case.find(k) is not None),'passed')
        message = '' if status=='passed' else case.find(status).get('message','')
        result[name] = [status,re.sub(r'0x[0-9a-f]+','address',message)]
    return result

before,after,legacy = outcomes(baseline),outcomes(out),outcomes(out/'legacy')
report = dict(baseline=len(before),current=len(after),legacy=len(legacy),
    changes={k:[before.get(k),after.get(k)] for k in before.keys()|after.keys() if before.get(k)!=after.get(k)},
    failures={k:v for k,v in (after|legacy).items() if v[0]!='passed'})
(out/'backend-comparison.json').write_text(json.dumps(report,indent=2,ensure_ascii=False))
assert not report['changes']
assert not after.keys()&legacy.keys() and all(v[0]=='passed' for v in legacy.values())
assert 'FAILED=[]' in (out/'frontend-tests.log').read_text()
print(len(after)+len(legacy),'backend tests,',len(report['failures']),'baseline failures')
asset = re.search(r'/assets/index-[\w-]+\.js',(ui/'dist/index.html').read_text()).group()
for name,total in [('selection',7),('browser',11),('related',9),('batch',1),('position',18)]:
    q = ui/name
    result = json.loads((q/'browser-results.json').read_text())
    assert len(result['checks'])==total and all(c.get('status','passed')=='passed' for c in result['checks'])
    assert not any(result.get(k) for k in ('failure','pageErrors','serverErrors','errors'))
    data = json.loads((q/('data-check.json' if name=='position' else 'data-results.json')).read_text())
    assert data and (name!='selection' or data['restored']['status']=='matched')
    if name!='batch':
        assert (q/'downloaded-manual.md').read_bytes()==manual
    log = (q/'server.log').read_text()
    assert asset in log and 'Traceback (most recent call last)' not in log and not re.search(r'HTTP/1.1" 5\d\d',log)
    traces = list(q.glob('*.zip'))
    assert traces and (name!='selection' or len(traces)==3)
    for trace in traces:
        with ZipFile(trace) as z:
            assert z.testzip() is None
    print(name,total,'browser scenarios,',len(traces),'readable traces,',asset)
