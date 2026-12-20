"""Check exact production inputs, baseline and live rerun. Never produce synthetic pytest outcomes."""
from pathlib import Path
from xml.etree import ElementTree
from collections import Counter
import hashlib, json, os, subprocess, re

root = Path(__file__).resolve().parents[2]
out = Path(os.environ['QA_OUTPUT_DIR'])
prior = out.parent / 'review-sales-release-20261220'
other = out.parent / 'model-brand-category-release-20261220'
base = '0cecfdd216decfde05fedd5a65c724375f50f7ff'
reference = 'bf8c1186cc6e37ae0c3086ad34922d9619c6e7dd'
os.chdir(root)
paths = ['backend','sql','sample_data','docs/clean-export-specs-release-20261215/run-full-tests.py']
assert (prior/'revision.txt').read_text().strip() == reference
assert (prior/'candidate-full.xml').read_bytes() == (other/'baseline.xml').read_bytes()
assert hashlib.sha256((other/'baseline.xml').read_bytes()).hexdigest()=='9f145c19a0197f69069e430f211945e4a98cb9d67f44c2157e3aff09000b37a1'
for rev in (reference,base):
    subprocess.run(['git','diff','--exit-code',rev,'--',*paths],check=True)
extra = subprocess.check_output(['git','ls-files','--others','--exclude-standard','--',*paths],text=True)
assert set(extra.splitlines()) <= {'backend/.venv'}
hashes = json.loads((other/'backend-inputs.json').read_text())
assert len(hashes)==445
for name,digest in hashes.items():
    assert hashlib.sha256(Path(name).read_bytes()).hexdigest()==digest,name
for name,digest in json.loads((prior/'tested-inputs.json').read_text()).items():
    if name.startswith('backend/'): assert hashes[name]==digest
def cases(path):
    records = {}
    for case in ElementTree.parse(path).iter('testcase'):
        key = case.get('classname')+'::'+case.get('name')
        assert key not in records
        records[key]=next(([v.tag,v.get('message','')] for v in case if v.tag in ('failure','error','skipped')),['passed',''])
    return records
def markers(path):
    result = ''
    for line in path.read_text().splitlines():
        match = re.fullmatch(r'([F.ExXs]+)(?:\s+\[\s*\d+%\])?',line)
        if not match: break
        result+=match[1]
    return result
original = cases(other/'baseline.xml')
expected=markers(prior/'candidate-full.log')
progress=markers(other/'candidate-full.log')
assert expected.startswith(progress) and len(expected)==len(original)==2632
assert Counter(v[0] for v in original.values()) == dict(failure=72,error=6,passed=2547,skipped=7)
report=dict(releaseBase=base,backendRevision=reference,verifiedInputs=len(hashes),tests=len(original),
            failures=72,errors=6,rerunProgress=len(progress),rerunMatches=True,complete=False)
if (other/'candidate-full.xml').is_file():
    current=cases(other/'candidate-full.xml')
    assert current==original, 'different names, outcomes or error messages'
    report.update(complete=True)
(out/'backend-check.json').write_text(json.dumps(report,indent=2))
print(report)
