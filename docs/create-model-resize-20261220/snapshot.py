"""Freeze sources for a consistent local rerun while other changes are in progress."""
from pathlib import Path
import hashlib
import os
import shutil

root = Path(__file__).resolve().parents[2]
target = Path(os.environ['QA_OUTPUT_DIR'])/'source'
target.mkdir(parents=True)
for folder in ('frontend/src','frontend/scripts','backend/app','backend/tests',
               'docs/create-model-resize-20261220','docs/model-brand-category-20261220',
               'docs/create-model-layout-acceptance-20261214','docs/review-sales-20261220'):
    shutil.copytree(root/folder,target/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc','*.db','.env*'))
for name in ('frontend/index.html','frontend/vite.config.ts','frontend/package.json',
             'frontend/package-lock.json','frontend/tsconfig.json','frontend/tsconfig.node.json',
             'docs/使用手册.md','docs/快手数据操作指南.md'):
    shutil.copyfile(root/name,target/name)
files = sorted(path for path in target.rglob('*') if path.is_file())
(target.parent/'source.sha256').write_text(''.join(
    f'{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(target)}\n' for p in files))
for name in ('frontend/node_modules','backend/.venv'):
    (target/name).symlink_to(root/name,target_is_directory=True)
