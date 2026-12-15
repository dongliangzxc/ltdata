"""Fast-forward local main's ref/index, preserving every working-tree file, then push."""
import os,sys,json,subprocess,hashlib
from pathlib import Path
ROOT=Path(sys.argv[1]).resolve();revision=sys.argv[2];OUT=Path(os.environ['QA_RELEASE_DIR'])
def git(*args):return subprocess.check_output(['git',*args],cwd=ROOT,text=True).strip()
revision=git('rev-parse',revision)
assert git('symbolic-ref','--short','HEAD')=='main'
assert not git('diff','--cached','--name-only'),'Existing staged changes must be preserved; refusing index update'
old=git('rev-parse','HEAD')
ancestor=subprocess.run(['git','merge-base','--is-ancestor',old,revision],cwd=ROOT).returncode==0
if not ancestor:
 previous=json.loads(Path(os.environ['QA_PREVIOUS_MAIN_RECORD']).read_text())
 assert old==previous['newMain'] and previous['trackedWorkingFilesPreserved'], 'Only this release owned unpublished main revision can be replaced after rebase'
 assert subprocess.run(['git','merge-base','--is-ancestor',old,'origin/main'],cwd=ROOT).returncode!=0, 'Never rewrite a published main revision'
 assert git('show',old+':frontend/src/components/CreateModelModal.tsx')==git('show',revision+':frontend/src/components/CreateModelModal.tsx')
 backup='refs/heads/codex/create-model-layout-pre-rebase-20261215-'+old[:7]
 existing=subprocess.run(['git','show-ref','--verify','--quiet',backup],cwd=ROOT).returncode==0
 if existing:assert git('rev-parse',backup)==old
 else:subprocess.run(['git','update-ref',backup,old,'0'*40],cwd=ROOT,check=True)
names=subprocess.check_output(['git','ls-files','-z'],cwd=ROOT).decode().split('\0')
def manifest():return {n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() if (ROOT/n).is_file() else None for n in names if n}
before=manifest();record={'oldMain':old,'newMain':revision,'oldIndexTree':git('write-tree')};(OUT/'local-main-before.json').write_text(json.dumps(record,indent=2))
subprocess.run(['git','update-ref','refs/heads/main',revision,old],cwd=ROOT,check=True)
try:subprocess.run(['git','read-tree',revision],cwd=ROOT,check=True)
except Exception:
 subprocess.run(['git','update-ref','refs/heads/main',old,revision],cwd=ROOT,check=True);raise
assert before==manifest(),'A tracked working file changed concurrently; inspect before continuing'
record['trackedWorkingFilesPreserved']=True;(OUT/'local-main-update.json').write_text(json.dumps(record,indent=2))
env={**os.environ,'GIT_SSH_COMMAND':'ssh -i /Users/linli04/.ssh/id_rsa.linli -o IdentitiesOnly=yes'}
subprocess.run(['git','push','origin','main'],cwd=ROOT,env=env,check=True)
print('Pushed tested commit through local main; tracked working files preserved')
