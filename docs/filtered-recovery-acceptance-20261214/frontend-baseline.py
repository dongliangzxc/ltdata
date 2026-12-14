from pathlib import Path
import shutil,subprocess,json
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/filtered-recovery-20261214';BASE=OUT/'frontend-baseline'
shutil.copytree(ROOT/'frontend/src',BASE/'src',dirs_exist_ok=True)
shutil.copy2(OUT/'before-index.tsx',BASE/'src/pages/Match/index.tsx')
mods=BASE/'node_modules'
if not mods.exists():mods.symlink_to(ROOT/'frontend/node_modules',target_is_directory=True)
results=[]
for name in ['components/DataPeriodFilter.test.cjs','pages/PlatformStats/index.system-filtered.test.cjs','pages/Upload/index.weekly.test.cjs']:
    r=subprocess.run(['/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node',str(BASE/'src'/name)],capture_output=True,text=True)
    results.append({'file':name,'exit':r.returncode,'output':r.stdout+r.stderr})
(OUT/'frontend-baseline-failures.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print([(x['file'],x['exit']) for x in results])
