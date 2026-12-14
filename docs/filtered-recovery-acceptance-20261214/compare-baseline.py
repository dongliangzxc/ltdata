"""Snapshot only source, replacing this fix's API with its saved pre-change version."""
from pathlib import Path
import shutil
ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'outputs/filtered-recovery-20261214'
BASE=OUT/'baseline/backend'
shutil.copytree(ROOT/'backend',BASE,dirs_exist_ok=True,ignore=shutil.ignore_patterns('.env*','.venv','__pycache__','.pytest_cache','uploads','exports','outputs','*.db','*.log'))
shutil.copy2(OUT/'before-rules_api.py',BASE/'app/api/rules_api.py')
shutil.copy2(OUT/'before-clean.py',BASE/'app/api/clean.py')
for name in ['sample_data', 'frontend', 'docs', 'sql']:
    target = BASE.parent/name
    if not target.exists(): target.symlink_to(ROOT/name, target_is_directory=True)
print(BASE)
