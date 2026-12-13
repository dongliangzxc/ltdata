"""Reconstruct only this task's pre-change business rules for comparison.

Run before compare-results.py. The baseline deliberately retains other local
in-flight work; HEAD is only used for the two files clean before this task.
"""
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = ROOT / 'outputs/overseas-fuzzy-20261213/baseline'
for name in ['backend', 'frontend', 'sample_data', 'sql']:
    shutil.copytree(ROOT/name, BASE/name, dirs_exist_ok=True,
                    ignore=shutil.ignore_patterns('.venv', 'node_modules', 'dist', 'uploads', 'exports', 'outputs', '__pycache__', '.pytest_cache', '.env'))
for name in ['backend/app/services/overseas_templates.py', 'frontend/src/pages/Upload/templateMapping.ts']:
    (BASE/name).write_bytes(subprocess.check_output(['git', 'show', 'HEAD:'+name], cwd=ROOT))
path = BASE/'backend/app/services/sales_workbook.py'
path.write_text(path.read_text().replace('return {header_key(field) for field in AMAZON_REPORT_FIELDS} <= {\n        header_key(str(value)) for value in row if value is not None\n    }', 'return AMAZON_REPORT_FIELDS <= {header_key(str(value)) for value in row if value is not None}'))
path = BASE/'backend/app/api/clean.py'
path.write_text(path.read_text().replace('    from app.services.overseas_templates import adapt_mapping\n', '')
                .replace('return adapt_mapping(columns, dict(template.mapping or {}), template.platform), list(template.ignore_columns or [])', 'return dict(template.mapping or {}), list(template.ignore_columns or [])')
                .replace('return adapt_mapping(columns, dict(best_template.mapping or {}), best_template.platform), list(best_template.ignore_columns or [])', 'return dict(best_template.mapping or {}), list(best_template.ignore_columns or [])'))
if not (BASE/'frontend/node_modules').exists():
    (BASE/'frontend/node_modules').symlink_to(ROOT/'frontend/node_modules', target_is_directory=True)
(BASE/'docs').mkdir(exist_ok=True)
shutil.copyfile(ROOT/'docs/使用手册.md', BASE/'docs/使用手册.md')
print(BASE)
