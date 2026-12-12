"""Re-run the candidate suite's failed/error cases against the pre-sort snapshot."""
from pathlib import Path
import json
import re
import subprocess
import sys

root=Path(__file__).resolve().parents[2]
out=root/'outputs/spec-order-20261212'
cases=list(dict.fromkeys(re.findall(r'^(?:FAILED|ERROR) (\S+)',(out/'backend-full-final.log').read_text(),re.M)))
(out/'baseline-failure-cases.json').write_text(json.dumps(cases,indent=2))
with (out/'baseline-failures-final.log').open('w') as log:
    result=subprocess.run([sys.executable,str(Path(__file__).with_name('run-full-tests.py')),
        str(out/'baseline/backend'),str(out/'baseline-failures.xml'),*cases],stdout=log,stderr=subprocess.STDOUT)
print(f'{len(cases)} baseline cases; exit {result.returncode}')
