"""Freeze source without .env, runtime data or credentials; preserve prior evidence."""
import hashlib,json,os,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/create-model-layout-20261214'));SOURCE=OUT/'verified-source'
if SOURCE.exists():raise SystemExit(f'Refusing to replace existing snapshot: {SOURCE}; choose a fresh QA_OUTPUT_DIR')
SOURCE.mkdir(parents=True)
for folder in ['backend/app','backend/tests','backend/alembic','sql','frontend/src','frontend/public','frontend/scripts']:
 if (ROOT/folder).exists():shutil.copytree(ROOT/folder,SOURCE/folder,ignore=shutil.ignore_patterns('__pycache__','*.pyc'))
for pattern in ['package*.json','tsconfig*.json','vite.config.ts','index.html']:
 for p in (ROOT/'frontend').glob(pattern):shutil.copy2(p,SOURCE/'frontend'/p.name)
(SOURCE/'frontend/node_modules').symlink_to(ROOT/'frontend/node_modules',target_is_directory=True)
(SOURCE/'docs').mkdir()
for name in ['使用手册.md','快手数据操作指南.md']:shutil.copy2(ROOT/'docs'/name,SOURCE/'docs'/name)
manifest={str(p.relative_to(SOURCE)):hashlib.sha256(p.read_bytes()).hexdigest() for p in SOURCE.rglob('*') if p.is_file() and 'node_modules' not in p.parts}
(OUT/'verified-source-manifest.json').write_text(json.dumps(manifest,indent=2));print(SOURCE)
