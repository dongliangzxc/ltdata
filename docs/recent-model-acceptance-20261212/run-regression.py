"""Repeat all frontend scripts and the dependency-derived backend regression set."""
import json, os, subprocess
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
OUT = Path(os.environ.get('QA_OUTPUT_DIR', ROOT / 'outputs/recent-model-20261212'))
OUT.mkdir(parents=True, exist_ok=True)
NODE = os.environ.get('QA_NODE', '/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node')
results = []
with (OUT / 'frontend-tests.log').open('w') as log:
    for file in sorted((ROOT / 'frontend/src').rglob('*.test.cjs')):
        run = subprocess.run([NODE, str(file)], cwd=ROOT / 'frontend', stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        log.write(str(file.relative_to(ROOT)) + '\n' + run.stdout + '\n')
        log.flush()
        results.append({'file': str(file.relative_to(ROOT)), 'exit_code': run.returncode})
(OUT / 'frontend-tests.json').write_text(json.dumps(results, indent=2))
modules = ['test_match_api', 'test_match_bulk_correction', 'test_match_series_filter', 'test_match_transfer', 'test_model_review', 'test_models_api_category', 'test_models_api_permissions', 'test_models_status_operator']
with (OUT / 'backend-tests.log').open('w') as log:
    backend = subprocess.run([str(ROOT / 'backend/.venv/bin/python'), '-m', 'pytest', *[f'backend/tests/{name}.py' for name in modules], '-q'], cwd=ROOT, stdout=log, stderr=subprocess.STDOUT)
print(json.dumps({'frontend_total': len(results), 'frontend_failed': [r for r in results if r['exit_code']], 'backend_exit_code': backend.returncode}, ensure_ascii=False))
raise SystemExit(1 if backend.returncode or any(r['exit_code'] for r in results) else 0)
