from pathlib import Path
import os,sys,tempfile,subprocess
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/sales-filter-20261214'))).resolve()
OUT.mkdir(parents=True,exist_ok=True)
base='--baseline' in sys.argv
source=OUT/'baseline' if base else ROOT
if base and not (source/'backend').is_dir():raise SystemExit('基线快照不存在；请先准备基线或使用发布目录的run-full-tests.py')
for name in (['sample_data','frontend','docs','sql'] if base else []):
    target=OUT/'baseline'/name
    if not target.exists() and (ROOT/name).exists():target.symlink_to(ROOT/name,target_is_directory=True)
runtime=Path(tempfile.mkdtemp(prefix='luotu-sales-tests-'))
env={**os.environ,'DATABASE_URL':f'sqlite:///{runtime}/main.db','ANALYTICS_DATABASE_URL':f'sqlite:///{runtime}/analytics.db','UPLOAD_DIR':str(runtime/'uploads'),'EXPORT_DIR':str(runtime/'exports'),'TRANSLATION_ENABLED':'false','LLM_ENABLED':'false','CLEAN_BACKGROUND_ENABLED':'false'}
related='--related' in sys.argv
label='related' if related else 'baseline-all' if base else 'backend-all'
modules=['tests/'+name+'.py' for name in ['test_sales_intervention','test_intervention_rules_api','test_rules_api_permissions','test_data_cleaner','test_filtered_recovery','test_filtered_items_sort','test_clean_api','test_incremental_clean_task','test_clean_task_queue','test_export_completion']] if related else ['tests/']
with (OUT/(label+'.log')).open('w') as log:
    p=subprocess.run([str(ROOT/'backend/.venv/bin/python'),'-m','pytest',*modules,'-q','--junitxml='+str(OUT/(label+'.xml'))],cwd=source/'backend',env=env,stdout=log,stderr=subprocess.STDOUT)
print(label,p.returncode);sys.exit(p.returncode)
