"""Keep both runs independent of concurrent edits. No user data or env files."""
import os
import shutil
from pathlib import Path
root = Path(__file__).resolve().parents[2]
dst = Path(os.environ['QA_OUTPUT_DIR'])/'source'
dst.mkdir(parents=True)
for name in ['backend/app','backend/tests','backend/alembic','frontend/src','frontend/scripts',
             'docs/review-sales-20261220','docs/create-model-layout-acceptance-20261214',
             'docs/create-model-resize-20261220','docs/model-brand-category-20261220',
             'docs/create-spec-options-20261228']:
    shutil.copytree(root/name,dst/name,ignore=shutil.ignore_patterns('__pycache__','*.pyc','.env*','*.db'))
for name in ['sql/init.sql','backend/pyproject.toml','backend/alembic.ini','frontend/index.html','frontend/vite.config.ts',
             'frontend/package.json','frontend/package-lock.json','frontend/tsconfig.json','frontend/tsconfig.node.json',
             'docs/使用手册.md','docs/快手数据操作指南.md']:
    (dst/name).parent.mkdir(exist_ok=True)
    shutil.copyfile(root/name,dst/name)
for name in ['frontend/node_modules','backend/.venv','sample_data','scripts']:
    (dst/name).symlink_to(root/name,target_is_directory=True)
