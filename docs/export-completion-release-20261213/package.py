"""Immutable tested Git/source/runtime/static manifests, no credentials."""
import os,json,hashlib,subprocess,tarfile,shutil
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ['QA_RELEASE_DIR']);lines=(OUT/'release-base.txt').read_text().splitlines();rows={x.split()[0]:x.split() for x in lines[1:]}
revision=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
meta={'revision':revision,'base_revision':lines[0],'base_images':{role:rows['/ltdata-'+name+'-1'][2] for role,name in [('backend','backend'),('frontend','frontend'),('worker','clean-worker')]}}
(OUT/'release-meta.json').write_text(json.dumps(meta,indent=2))
paths=['frontend','backend/app/api/export.py','backend/app/api/match_api.py','backend/app/services/exporter.py','backend/app/services/export_completion.py','backend/tests/test_export_completion.py','backend/tests/test_match_bulk_correction.py','docs/使用手册.md','docs/export-completion-acceptance-20261213','docs/export-completion-release-20261213','问题记录.md']
names=subprocess.check_output(['git','ls-files','-z',*paths],cwd=ROOT).decode().split('\0');source={n:hashlib.sha256((ROOT/n).read_bytes()).hexdigest() for n in names if n}
(OUT/'source-manifest.json').write_text(json.dumps(source,ensure_ascii=False,indent=2))
dist=OUT/'ui-final';shutil.copytree(ROOT/'frontend/dist',dist,dirs_exist_ok=True);assets={str(p.relative_to(dist)):hashlib.sha256(p.read_bytes()).hexdigest() for p in dist.rglob('*') if p.is_file()};assert 'index.html'in assets and not any(Path(p).name.startswith('._') for p in assets)
(OUT/'frontend-manifest.json').write_text(json.dumps(assets,indent=2))
with tarfile.open(OUT/'frontend-dist.tar.gz','w:gz') as tar:
 for n in sorted(assets):tar.add(dist/n,arcname=n)
with tarfile.open(OUT/'release-bundle.tar.gz','w:gz') as tar:
 for n in ['release-meta.json','source-manifest.json','frontend-manifest.json','frontend-dist.tar.gz','runtime-baseline-manifest.json','runtime-candidate-manifest.json','data-before-prepare.json','test-comparison.json']:tar.add(OUT/n,arcname=n)
print({'revision':revision,'source_files':len(source),'runtime_modules':len(json.loads((OUT/'runtime-candidate-manifest.json').read_text())),'assets':len(assets)})
