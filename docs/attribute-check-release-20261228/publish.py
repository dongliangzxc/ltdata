"""Deploy one previously tested fast-forward revision. Run from the clean candidate root."""
from pathlib import Path
import hashlib,json,os,subprocess,sys,shlex,tarfile

out=Path(os.environ['O'])
d=Path('docs/attribute-check-release-20261228')
def git(*args):
    return subprocess.check_output(['git','-c','core.quotePath=false',*args],text=True).strip()
def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()
def runtime(root):
    return {str(f.relative_to(root)):sha(f) for path in ('app','alembic/versions') for f in (root/path).rglob('*.py')}
revision=git('rev-parse','HEAD')
base=(out/'base.txt').read_text().strip()
assert not git('diff','--name-only','HEAD')
assert git('ls-remote','origin','refs/heads/main').split()[0]==revision
assert git('rev-parse','HEAD~2')==base
assert set(git('diff','--name-only','HEAD^','HEAD').splitlines())=={str(d/n) for n in ['mysql.py','publish.py','deploy.sh']}
subprocess.run([sys.executable,d/'check.py'],check=True)
files=git('diff','--name-only',base,revision).splitlines()
dist=out/'dist'
base_runtime=json.loads((out/'preflight.json').read_text())['runtime']
candidate=runtime(Path('backend'))
assert {k for k in set(base_runtime)|set(candidate) if candidate.get(k)!=base_runtime.get(k)} == {
    name.removeprefix('backend/') for name in files if name.startswith(('backend/app/','backend/alembic/versions/'))}
manifest={str(p.relative_to(dist)):sha(p) for p in dist.rglob('*') if p.is_file()}
(out/'frontend-manifest.json').write_text(json.dumps(manifest,indent=2))
with tarfile.open(out/'frontend.tar.gz','w:gz') as tar:
    for name in manifest:
        tar.add(dist/name,arcname=name)
meta=dict(revision=revision,base=base,base_runtime=base_runtime,runtime=candidate,frontend=manifest,
          files={name:sha(Path(name)) for name in files},bundle=sha(out/'frontend.tar.gz'))
(out/'meta.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False))
archive=out/'artifacts.tar.gz'
with tarfile.open(archive,'w:gz') as tar:
    for name in ['meta.json','frontend.tar.gz']:
        tar.add(out/name,arcname=name)
target='root@39.107.251.184'
ssh=['ssh','-T','-o','BatchMode=yes','-o','ConnectTimeout=15','-o','ServerAliveInterval=15',target]
cmd=f"""set -euo pipefail
cd /root/luotu/ltdata
test "$(git rev-parse HEAD)" = {base}
git fetch origin main
test "$(git rev-parse origin/main)" = {revision}
test "$(git rev-parse {revision}~2)" = {base}
release=$(mktemp -d /tmp/luotu-attribute-check-{revision[:9]}.XXXXXX)
echo "$release"
cat > "$release/artifacts.tar.gz"
echo "{sha(archive)}  $release/artifacts.tar.gz" | sha256sum -c -
tar -xzf "$release/artifacts.tar.gz" -C "$release"
git show {revision}:{d}/deploy.sh > "$release/deploy.sh"
"""
remote=subprocess.check_output(ssh+['bash -c '+shlex.quote(cmd)],stdin=archive.open('rb'),text=True)
print(remote,flush=True)
release=remote.splitlines()[0]
assert release.startswith('/tmp/luotu-attribute-check-'+revision[:9]+'.') and len(release.split())==1
(out/'remote-dir.txt').write_text(release)
confirmed=False
with subprocess.Popen(ssh+[shlex.join(['bash',release+'/deploy.sh',revision,base,release])],
                      stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True) as proc:
    try:
        for line in proc.stdout:
            print(line,end='',flush=True)
            if line.strip()=='RELEASE_AWAITING_PUBLIC_CHECK':
                with (out/'public.log').open('w') as f:
                    subprocess.run(['node',d/'public.cjs'],stdout=f,stderr=subprocess.STDOUT,timeout=300,check=True)
                proc.stdin.write('VERIFIED\n')
                proc.stdin.flush()
                confirmed=True
    finally:
        proc.stdin.close()
        for line in proc.stdout:
            print(line,end='',flush=True)
        status=proc.wait()
assert status==0 and confirmed
