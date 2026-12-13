"""Summarise actual evidence, preserving failures rather than treating counts as acceptance."""
import json,re,hashlib,os,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(os.environ.get('QA_SOURCE_ROOT',Path(__file__).resolve().parents[2]));OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/export-completion-20261213'))
def suite(path):
    tree=ET.parse(path);bad={};status={'passed':0,'failed':0,'errors':0,'skipped':0}
    for case in tree.iter('testcase'):
        fail=case.find('failure');error=case.find('error');skip=case.find('skipped')
        if fail is not None or error is not None:
            issue=fail if fail is not None else error;key=case.attrib['classname']+'::'+case.attrib['name']
            msg=issue.attrib.get('message','').replace(str(OUT/'baseline'),'<root>').replace(str(ROOT),'<root>')
            msg=re.sub(r'/private/var/folders/[^\s\'\"]+', '<temp>',msg)
            msg=re.sub(r'/var/folders/[^\s\'\"]+', '<temp>',msg)
            bad[key]=msg;status['failed' if fail is not None else 'errors']+=1
        elif skip is not None:status['skipped']+=1
        else:status['passed']+=1
    return {'status':status,'issues':bad}
current=suite(OUT/'backend-full.xml');baseline=suite(OUT/'baseline/backend-full.xml');related=suite(OUT/'backend-tests.xml')
added=sorted(set(current['issues'])-set(baseline['issues']));removed=sorted(set(baseline['issues'])-set(current['issues']))
changed=[key for key in current['issues'].keys() & baseline['issues'].keys() if current['issues'][key]!=baseline['issues'][key]]
browser=json.loads((OUT/'browser-results.json').read_text());assert browser['checks'] and all(x['status']=='passed' for x in browser['checks']);assert browser['pageErrors']==[] and browser['serverErrors']==[]
assert not added,(added,'new failures')
manual=(OUT/'downloaded-manual.md').read_bytes()==(ROOT/'docs/使用手册.md').read_bytes();assert manual
frontend=json.loads((OUT/'baseline/frontend-failures.json').read_text());assert all(hashlib.sha256((ROOT/'frontend'/f).read_bytes()).hexdigest()==sha for f,sha in frontend['unchangedInputs'].items())
files=['backend/app/services/export_completion.py','backend/app/api/export.py','backend/app/api/match_api.py','backend/app/services/exporter.py','backend/tests/test_export_completion.py','backend/tests/test_match_bulk_correction.py','frontend/src/pages/Match/index.tsx','frontend/src/pages/Match/index.export-completion.test.cjs','frontend/src/pages/Export/index.tsx','frontend/src/pages/Export/index.completion.test.cjs','frontend/src/pages/MatchResults/index.tsx','frontend/src/pages/Manual/content.json','docs/使用手册.md','docs/快手数据操作指南.md']
shas={f:hashlib.sha256((ROOT/f).read_bytes()).hexdigest() for f in files};(OUT/'source-sha256.json').write_text(json.dumps(shas,ensure_ascii=False,indent=2))
raw=lambda file:next((line for line in reversed(file.read_text().splitlines()) if re.search(r'\d+ (?:failed|passed)',line)), '')
result={'backendFullSummary':raw(OUT/'backend-full-final.log'),'baselineFullSummary':raw(OUT/'baseline/backend-full-final.log'),'junitCountsNote':'JUnit passed includes XPASS; skipped includes XFAIL. See raw summaries for pytest categories.','backendFull':current['status'],'baselineFull':baseline['status'],'related':related['status'],'newFailures':added,'removedFailures':removed,'changedFailureReasons':changed,'issues':current['issues'],'browser':{'passed':len(browser['checks']),'pageErrors':browser['pageErrors'],'serverErrors':browser['serverErrors']},'manualDownloadExact':manual,'dataCheck':json.loads((OUT/'data-check.json').read_text()),'frontendFailureInputsUnchanged':True,'deployed':False}
(OUT/'final-verification.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in result.items() if k not in ['issues','dataCheck']},ensure_ascii=False,indent=2))
