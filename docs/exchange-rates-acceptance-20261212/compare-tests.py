"""Compare JUnit failure identities against the same tests on saved pre-change sources."""
import os,json,subprocess,sys
from pathlib import Path
import xml.etree.ElementTree as ET
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/exchange-rates-20261212'

def failures(path):
    root=ET.parse(path).getroot();result={}
    for case in root.iter('testcase'):
        issue=case.find('failure')
        if issue is None:issue=case.find('error')
        if issue is not None:
            key=case.get('classname')+'::'+case.get('name')
            result[key]={'file':case.get('classname').replace('.','/')+'.py','name':case.get('name'),'reason':issue.get('message','')}
    return result
current=failures(OUT/os.environ.get('QA_CURRENT_XML','backend-full.xml'))
files=sorted({v['file'] for v in current.values() if (OUT/'baseline/backend'/v['file']).exists()})
env={**os.environ,'QA_BACKEND':str(OUT/'baseline/backend'),'QA_TEST_NAME':'baseline-failures'}
existing = OUT/'baseline-failures.xml'
covered = set()
if existing.exists():
    covered = {case.get('classname').replace('.','/')+'.py' for case in ET.parse(existing).iter('testcase')}
missing = [file for file in files if file not in covered]
exit_code = None
if missing or not existing.exists():
    env['QA_TEST_NAME'] = 'baseline-extra'
    with (OUT/'baseline-extra.log').open('w') as log:
        run=subprocess.run([sys.executable,str(Path(__file__).parent/'run-tests.py'),*missing],env=env,stdout=log,stderr=subprocess.STDOUT)
    exit_code=run.returncode
    extra=OUT/'baseline-extra.xml'
    if not extra.exists():raise RuntimeError('Baseline did not produce JUnit')
    combined=ET.Element('testsuites')
    for source in ([existing] if existing.exists() else [])+[extra]:
        for suite in ET.parse(source).getroot():combined.append(suite)
    ET.ElementTree(combined).write(existing,encoding='utf-8',xml_declaration=True)
baseline=failures(OUT/'baseline-failures.xml')
comparison={'current_failure_count':len(current),'baseline_failure_count':len(baseline),'introduced':sorted(set(current)-set(baseline)),'shared':sorted(set(current)&set(baseline)),'baseline_only':sorted(set(baseline)-set(current)),'current_failures':current,'baseline_failures':baseline,'changed_reasons':{key:{'current':current[key]['reason'],'baseline':baseline[key]['reason']} for key in sorted(set(current)&set(baseline)) if current[key]['reason'] != baseline[key]['reason']},'baseline_extra_process_exit':exit_code}
(OUT/os.environ.get('QA_COMPARISON_JSON','test-comparison.json')).write_text(json.dumps(comparison,ensure_ascii=False,indent=2))
print({k:v for k,v in comparison.items() if k not in ['current_failures','baseline_failures','shared']})
