"""Reconstruct the pre-change backend without discarding unrelated workspace work."""
import os,shutil,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];BASE=ROOT/'outputs/export-completion-20261213/baseline'
if '--prepare' in sys.argv:
    BASE.mkdir(parents=True,exist_ok=True)
    shutil.copytree(ROOT/'backend',BASE/'backend',ignore=shutil.ignore_patterns('.venv','__pycache__','outputs','*.db','.env','uploads','exports','.pytest_cache'),dirs_exist_ok=True)
    for directory in ['sample_data','sql']:
        target=BASE/directory
        if not target.exists():target.symlink_to(ROOT/directory,target_is_directory=True)
    (BASE/'backend/app/api/export.py').write_bytes(subprocess.check_output(['git','show','HEAD:backend/app/api/export.py'],cwd=ROOT))
    p=BASE/'backend/app/api/match_api.py';s=p.read_text().replace('from app.services.export_completion import ensure_export_tasks_complete\n','').replace('    ensure_export_tasks_complete(db, [job_id for job_id, in q.with_entities(MatchResult.clean_job_id).distinct().all()])\n','');p.write_text(s)
    p=BASE/'backend/app/services/exporter.py';s=p.read_text().replace('    include_unfinished: bool = False,\n','').replace('EXPORTABLE_CLEAN_JOB_STATUSES + (("queued", "created", "cleaning", "matching", "processing", "failed", "error") if include_unfinished else ())','EXPORTABLE_CLEAN_JOB_STATUSES');p.write_text(s)
    (BASE/'backend/tests/test_export_completion.py').unlink(missing_ok=True)
    # This test file was clean before the task. Restore its pre-change contract.
    (BASE/'backend/tests/test_match_bulk_correction.py').write_bytes(subprocess.check_output(['git','show','HEAD:backend/tests/test_match_bulk_correction.py'],cwd=ROOT))
    print('Prepared',BASE)
else:
    env={**os.environ,'QA_BACKEND':str(BASE/'backend'),'QA_OUTPUT_DIR':str(BASE)}
    with (BASE/'backend-full-final.log').open('w') as log:
        code=subprocess.run([str(ROOT/'backend/.venv/bin/python'),str(Path(__file__).with_name('run-tests.py')),'--full'],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT).returncode
    print('Baseline test exit',code,'see',BASE/'backend-full-final.log')
