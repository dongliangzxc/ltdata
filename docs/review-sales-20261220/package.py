from pathlib import Path
import os,json,subprocess,hashlib,tarfile
out=Path(os.environ["O"]).resolve()
def git(*args):return subprocess.check_output(['git','-c','core.quotePath=false',*args],text=True).strip()
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def save(key,value):(out/key).write_text(json.dumps(value,indent=2,ensure_ascii=False))
cfg=json.loads((out/'config.json').read_text())
rev=git('rev-parse','HEAD')
base=git('rev-parse','HEAD^')
assert base=='ded421a016c188003c9e3a608ec7b978810b62ec'
assert not git('diff','HEAD','--name-only')
files=git('diff','--name-only',base,'HEAD').splitlines()
for name,digest in json.loads((out/'tested-inputs.json').read_text()).items():
    assert sha(Path(name))==digest,name
assert sha(Path('docs/使用手册.md'))==sha(out/'final/browser/downloaded-manual.md')
save('tested-files.json',{f:sha(Path(f)) for f in files})
dist=out/'final/dist'
manifest={str(p.relative_to(dist)):sha(p) for p in dist.rglob('*') if p.is_file()}
save('frontend-manifest.json',manifest)
with tarfile.open(out/'frontend-dist.tar.gz','w:gz') as tf:
    for key in manifest:tf.add(dist/key,arcname=key)
save('release-meta.json',dict(revision=rev,base_revision=base,database_revision='p93a1b2c3d4e5',frontend_sha256=sha(out/'frontend-dist.tar.gz'),base_api=cfg['ltdata-backend-1']['image'],base_frontend=cfg['ltdata-frontend-1']['image'],base_worker=cfg['ltdata-clean-worker-1']['image']))
subprocess.run([os.environ['P'],'docs/review-sales-20261220/verify-package.py',str(out)],check=True)
with tarfile.open(out/'artifacts.tar.gz','w:gz') as tf:
    for f in ['release-meta.json','api-baseline-manifest.json','api-candidate-manifest.json','tested-files.json','frontend-manifest.json','frontend-dist.tar.gz','test-comparison.json','frontend-results.log','typescript.log','acceptance.json']:
        tf.add(out/f,arcname=f)
print('ready',rev)
