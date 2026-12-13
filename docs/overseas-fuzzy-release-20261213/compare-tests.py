"""Require no new or changed full-suite failure against exact official baseline."""
import json
import os
import re
import xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
def load(path):
 tree=ET.parse(path);failed={}
 for c in tree.iter('testcase'):
  issue=c.find('failure')
  if issue is None:issue=c.find('error')
  if issue is not None:failed[c.attrib['classname']+'::'+c.attrib['name']]={'type':issue.tag,'message':issue.attrib.get('message',''),'detail':issue.text or ''}
 return tree,failed
def normal(value):
 value=value.replace(str(OUT/'baseline'),str(ROOT));value=re.sub('pytest-[0-9]+','pytest-RUN',value);value=re.sub(r'0x[0-9a-f]+','0xADDRESS',value);return value
current,c=load(OUT/'candidate-full.xml');baseline,b=load(OUT/'baseline-full.xml')
result={'candidate_suites':[s.attrib for s in current.iter('testsuite')],'baseline_suites':[s.attrib for s in baseline.iter('testsuite')],'candidate_failed':len(c),'baseline_failed':len(b),'new':sorted(set(c)-set(b)),'resolved':sorted(set(b)-set(c)),'changed':[k for k in c.keys()&b.keys() if c[k]['type']!=b[k]['type'] or normal(c[k]['message'])!=normal(b[k]['message'])],'candidate':c,'baseline':b}
retry_path=OUT/'baseline-fixture-retry.xml'
if retry_path.is_file():
 retry,_=load(retry_path)
 passed={case.attrib['classname']+'::'+case.attrib['name'] for case in retry.iter('testcase') if case.find('failure') is None and case.find('error') is None and case.find('skipped') is None}
 result['baseline_fixture_corrected']=sorted(set(result['resolved'])&passed)
 result['baseline_effective_failed']=len(b)-len(result['baseline_fixture_corrected'])
(OUT/'test-comparison.json').write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({k:v for k,v in result.items() if k not in ['candidate','baseline']},ensure_ascii=False,indent=2))
assert not result['new'] and not result['changed']
