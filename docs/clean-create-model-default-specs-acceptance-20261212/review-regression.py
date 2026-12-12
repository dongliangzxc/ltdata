"""Validate source hashes relevant to this suite, and retain concurrent unrelated edits."""
import hashlib,json,os,copy,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
OUT=Path(os.environ.get('QA_OUTPUT_DIR', ROOT/'outputs/clean-create-model-default-specs-20261212'))
r=json.loads((OUT/'regression-comparison.json').read_text())
m=json.loads((OUT/'backend-source-manifest.json').read_text())
files=['test_models_api_category.py','test_models_api_permissions.py','test_models_status_operator.py','test_model_review.py','test_clean_api.py','test_match_series_filter.py','test_metadata_api.py','test_match_api.py','test_brands_api.py','test_brands_api_permissions.py','test_metadata_spec_syncer.py']
changed=[rel for rel,h in m.items() if hashlib.sha256((ROOT/'backend'/rel).read_bytes()).hexdigest()!=h]
relevant=[rel for rel in changed if rel.startswith('app/') or rel in ['tests/conftest.py', *['tests/'+f for f in files]]]
baseline=copy.deepcopy(r['baseline'])
rechecked=[]
if (OUT/'backend-baseline-fixture-recheck.xml').exists():
 for c in ET.parse(OUT/'backend-baseline-fixture-recheck.xml').getroot().findall('.//testcase'):
  name=c.attrib['classname']+'.'+c.attrib['name']
  assert c.find('failure') is None and c.find('error') is None
  if name in baseline['failures']:
   baseline['failures'].pop(name);baseline['passed']+=1;rechecked.append(name)
result={'sameFailures':baseline['failures']==r['candidate']['failures'],'baselineFixtureRechecks':rechecked,'rawBaseline':r['baseline'],'concurrentChanges':changed,'changedTestedDependencies':relevant,'frontend':r['frontend'],'baseline':baseline,'candidate':r['candidate']}
(OUT/'final-regression-review.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
assert result['sameFailures'] and not relevant and not result['frontend']['failed']
print(json.dumps(result,ensure_ascii=False,indent=2))
