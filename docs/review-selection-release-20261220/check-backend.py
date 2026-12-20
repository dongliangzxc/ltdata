"""Verify unchanged backend/test inputs against the approved production run."""
from pathlib import Path
from hashlib import sha256
from xml.etree import ElementTree
import json,os,subprocess
out=Path(os.environ['QA_OUTPUT_DIR'])
base='6143a4f7f5f5d8871d9ec61d1cc3098d6212d54e'
prior=out.parent/'review-fields-release-20261220'
assert json.loads((prior/'release-meta.json').read_text())['revision']==base
assert (prior/'remote-after.log').read_text().split()[0]==base
paths=['backend','sql','sample_data','docs/clean-export-specs-release-20261215/run-full-tests.py']
def git(*args):
    return subprocess.check_output(['git',*args])
assert not git('diff','--name-only',base,'--',*paths)
assert set(git('ls-files','--others','--exclude-standard','--',*paths).decode().splitlines()) <= {'backend/.venv'}
files=[i.decode() for i in git('ls-tree','-rz','--name-only',base,'--',*paths).split(b'\0') if i]
assert len(files)==446
hashes={f:sha256(Path(f).read_bytes()).hexdigest() for f in files}
tested=json.loads((prior/'tested-backend.json').read_text())
assert len(tested)==362
assert tested=={k:v for k,v in hashes.items() if k.startswith('backend/')}
xml=prior/'retest/candidate-full.xml'
assert sha256(xml.read_bytes()).hexdigest()=='58f02ecd99e14174cc197917fcf4b09219b01c5a8636e0670b643b94bf754eeb'
cases=list(ElementTree.parse(xml).iter('testcase'))
assert len(cases)==2659 and sum(c.find('failure') is not None for c in cases)==72 and sum(c.find('error') is not None for c in cases)==6
assert '72 failed, 2572 passed, 1 skipped, 6 xfailed, 2 xpassed, 6 errors' in (prior/'retest/candidate-full.log').read_text()
(out/'backend-inputs.json').write_text(json.dumps(hashes,indent=2,ensure_ascii=False))
report={'base':base,'verifiedFiles':len(files),'backendManifestMatches':len(tested),'report':str(xml),'reuse':True,'tests':len(cases),'failures':72,'errors':6}
(out/'backend-check.json').write_text(json.dumps(report,indent=2))
print(report)
