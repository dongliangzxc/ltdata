"""Retain the production lock until HTTPS smoke checks succeed. EOF triggers rollback."""
import os
from pathlib import Path
import subprocess

scripts = Path(__file__).resolve().parent
out = Path(os.environ['O'])
ssh = ['ssh', '-T', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=15', 'root@39.107.251.184']
cmd = 'bash /tmp/luotu-model-review-export-20261220/source/docs/model-review-export-20261220/deploy.sh'
confirmed = False
with subprocess.Popen(ssh+[cmd], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                      stderr=subprocess.STDOUT, text=True) as proc:
    try:
        for line in proc.stdout:
            print(line, end='', flush=True)
            if line.strip() == 'RELEASE_LOCK_HELD_AWAITING_VERIFICATION':
                with (out/'public.log').open('w') as f:
                    subprocess.run([os.environ['QA_NODE'], scripts/'public.cjs'], timeout=360,
                                   stdout=f, stderr=subprocess.STDOUT, check=True)
                proc.stdin.write('VERIFIED\n')
                proc.stdin.flush()
                confirmed = True
    finally:
        proc.stdin.close()
        for line in proc.stdout:
            print(line, end='', flush=True)
        code = proc.wait()
if code or not confirmed:
    raise SystemExit('Release verification failed, inspect deployment log')
print('RELEASE_VERIFIED')
