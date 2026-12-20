"""Transfer verified release artifacts and build images from the exact commit on origin/main."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import shlex

out=Path(os.environ['O'])
target='root@39.107.251.184'
release='/tmp/luotu-model-review-export-20261220'
repo='/root/luotu/ltdata'
revision=json.loads((out/'release-meta.json').read_text())['revision']
assert subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip()==revision
assert subprocess.check_output(['git','ls-remote','origin','refs/heads/main'],text=True).split()[0]==revision
artifact=out/'artifacts.tar.gz'
digest=hashlib.sha256(artifact.read_bytes()).hexdigest()
command=f"""set -euo pipefail
cd {repo}
test "$(git rev-parse HEAD)" = f7126ed0fd8e44df2bc64d64da350a2356af3c95
test -z "$(git diff HEAD --name-only)"
git fetch origin main
test "$(git rev-parse origin/main)" = {revision}
mkdir -m 700 {release}
cat > {release}/artifacts.tar.gz
echo '{digest}  {release}/artifacts.tar.gz' | sha256sum -c -
tar -xzf {release}/artifacts.tar.gz -C {release}
git show {revision}:docs/model-review-export-20261220/build-images.sh | bash
"""
with artifact.open('rb') as data:
    subprocess.run(['ssh','-o','BatchMode=yes','-o','ConnectTimeout=15',target,'bash -c '+shlex.quote(command)],stdin=data,check=True)
