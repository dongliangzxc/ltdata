"""Verify unmodified backend inputs against the deployed revision, without synthesizing test results."""
import os, json, re, hashlib, subprocess
from pathlib import Path
from xml.etree import ElementTree

root = Path(__file__).resolve().parents[2]
os.chdir(root)
out = Path(os.environ['QA_OUTPUT_DIR'])
prior = out.parent/'review-sales-release-20261220'
base = 'bf8c1186cc6e37ae0c3086ad34922d9619c6e7dd'
assert (prior/'revision.txt').read_text().strip() == base
assert (prior/'candidate-full.xml').read_bytes()==(out/'baseline.xml').read_bytes()
test_paths = ['backend', 'sql', 'sample_data', 'docs/clean-export-specs-release-20261215/run-full-tests.py']
subprocess.run(['git','diff','--exit-code',base,'--',*test_paths],check=True)
extras = subprocess.check_output(['git','ls-files','--others','--exclude-standard','--',*test_paths],text=True).splitlines()
assert set(extras) <= {'backend/.venv'}, extras
records = subprocess.check_output(['git','ls-tree','-rz',base,'--',*test_paths]).split(b'\0')
hashes = {}
for record in records:
    if not record: continue
    meta,name = record.split(b'\t',1)
    path = Path(os.fsdecode(name))
    data = path.read_bytes()
    assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==meta.split()[2].decode(),path
    hashes[str(path)] = hashlib.sha256(data).hexdigest()
for name,digest in json.loads((prior/'tested-inputs.json').read_text()).items():
    if name.startswith('backend/'): assert hashes[name]==digest
(out/'backend-inputs.json').write_text(json.dumps(hashes,indent=2,ensure_ascii=False))
def progress(log):
    markers = []
    for row in log.splitlines():
        m = re.fullmatch(r'([F.ExXs]+)(?:\s+\[\s*\d+%\])?',row)
        if not m: break
        markers.append(m[1])
    return ''.join(markers)
b = progress((prior/'candidate-full.log').read_text())
a = progress((out/'candidate-full.log').read_text())
suite=ElementTree.parse(out/'baseline.xml').find('testsuite')
assert len(b)==int(suite.get('tests'))==2632
assert b.startswith(a) and a
result = dict(base=base,verified_files=len(hashes),backend_files=sum(name.startswith('backend/') for name in hashes),
              baseline_tests=len(b),baseline_failures=int(suite.get('failures')),baseline_errors=int(suite.get('errors')),
              baseline_xml_sha256=hashlib.sha256((out/'baseline.xml').read_bytes()).hexdigest(),
              rerun_markers_seen=len(a),rerun_progress_agrees=True)
(out/'backend-evidence.json').write_text(json.dumps(result,indent=2))
print(result)
