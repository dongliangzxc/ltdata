"""Deploy the pushed commit's tested static assets while holding the shared release lock."""
import hashlib
import os
from pathlib import Path
import shlex
import subprocess
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
out = Path(os.environ["QA_OUTPUT_DIR"]).resolve()
os.chdir(root)
ssh = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=15", "-o", "ServerAliveInterval=15",
       "root@39.107.251.184"]


def git(*args):
    return subprocess.check_output(["git", *args], text=True).strip()


def remote(command):
    return [*ssh, "bash -c " + shlex.quote(command)]


revision = git("rev-parse", "HEAD")
assert git("rev-parse", "HEAD^") == "6143a4f7f5f5d8871d9ec61d1cc3098d6212d54e"
assert not git("diff", "HEAD", "--name-only")
assert git("ls-remote", "origin", "refs/heads/main").split()[0] == revision
assert not os.environ.get("QA_PREFLIGHT") and not os.environ.get("PYTHONOPTIMIZE")
subprocess.run([sys.executable, here/"verify-release.py"], check=True)
archive = out/"frontend.tar.gz"
digest = hashlib.sha256(archive.read_bytes()).hexdigest()
repo = "/root/luotu/ltdata"
prepare = f"""set -euo pipefail
cd {repo}
git fetch origin main
test "$(git rev-parse origin/main)" = {revision}
release=$(mktemp -d /tmp/luotu-review-selection-{revision[:12]}-XXXXXX)
cat > "$release/frontend.tar.gz"
echo "{digest}  $release/frontend.tar.gz" | sha256sum -c - >&2
echo "$release"
"""
with archive.open("rb") as data:
    release = subprocess.check_output(remote(prepare),stdin=data,text=True).strip()
assert release.startswith("/tmp/luotu-review-selection-"+revision[:12]+"-")
print("Remote evidence directory",release,flush=True)
deploy = f"""set -euo pipefail
cd {repo}
script=$(git show {revision}:docs/review-selection-release-20261220/deploy.sh)
exec bash -c "$script" -- {revision} {shlex.quote(release)}
"""
with subprocess.Popen(remote(deploy), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, text=True) as proc:
    verified = False
    for line in proc.stdout:
        print(line,end='',flush=True)
        if line.strip()=="AWAIT_PUBLIC_CHECK":
            try:
                with (out/"public.log").open("w") as log:
                    subprocess.run([os.environ["QA_NODE"],here/"public.cjs"],stdout=log,
                                   stderr=subprocess.STDOUT,timeout=300,check=True)
                print((out/"public.log").read_text(),flush=True)
                proc.stdin.write("VERIFIED\n")
                proc.stdin.flush()
            finally:
                proc.stdin.close()
        if line.strip()=="VERIFIED "+revision:
            verified = True
    assert proc.wait()==0 and verified
