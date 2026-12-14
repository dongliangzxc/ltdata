"""Reproduce failures with only this delivery's application changes removed."""
import os,sys,json,shutil,subprocess,xml.etree.ElementTree as ET
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/filtered-reason-20261214';NODE='/Users/linli04/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node'
mode=sys.argv[1]
if mode=='frontend':
 base=OUT/'baseline-frontend';shutil.copytree(ROOT/'frontend/src',base/'src',dirs_exist_ok=True);(base/'node_modules').symlink_to(ROOT/'frontend/node_modules',target_is_directory=True) if not (base/'node_modules').exists() else None
 p=base/'src/pages/Match/index.tsx';s=p.read_text()
 s=s.replace("  const [reasonInput, setReasonInput] = useState('')\n  const [reasonKeyword, setReasonKeyword] = useState('')\n",'').replace(', sortBy, reasonKeyword]',', sortBy]')
 s=s.replace("    setReasonInput('')\n    setReasonKeyword('')\n",'').replace("              setReasonInput('')\n              setReasonKeyword('')\n",'')
 start=s.index('  const applyReasonFilter =');end=s.index('  const filteredQueryKey =',start);s=s[:start]+s[end:]
 s=s.replace("      reason_keyword: activeTab === 'filtered' ? reasonKeyword || undefined : undefined,\n",'')
 start=s.index('                <Text>过滤原因</Text>');end=s.index('                <Checkbox',start);s=s[:start]+s[end:]
 s=s.replace(" || activeTab === 'filtered') && (",') && (').replace(" === 0 && activeTab !== 'filtered'",' === 0');p.write_text(s)
 results=[]
 for x in json.loads((OUT/'frontend-results.json').read_text()):
  if not x['exit']:continue
  r=subprocess.run([NODE,str(base/x['file'])],cwd=base,capture_output=True,text=True);results.append({'file':x['file'],'candidate_exit':x['exit'],'baseline_exit':r.returncode,'same_failure':x['output'].split('    at ')[0].split('Error:')[-1]==(r.stdout+r.stderr).split('    at ')[0].split('Error:')[-1],'output':r.stdout+r.stderr})
 (OUT/'frontend-baseline-results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2));print([(x['file'],x['baseline_exit'],x['same_failure']) for x in results])
else:
 if not (OUT/'sample_data').exists():(OUT/'sample_data').symlink_to(ROOT/'sample_data',target_is_directory=True)
 base=OUT/'baseline-backend';shutil.copytree(ROOT/'backend/app',base/'app',dirs_exist_ok=True);shutil.copytree(ROOT/'backend/tests',base/'tests',dirs_exist_ok=True)
 shutil.copytree(ROOT/'backend/alembic',base/'alembic',dirs_exist_ok=True);shutil.copy2(ROOT/'backend/alembic.ini',base/'alembic.ini')
 p=base/'app/api/rules_api.py';s=p.read_text().replace('    reason_keyword: Optional[str] = Query(None, max_length=500),\n','');s=s.replace('    # Search the historical reason snapshot literally; %, _ and / are text.\n    reason = (reason_keyword or "").strip()\n    if reason:\n        q = q.filter(FilteredItem.matched_reason.contains(reason, autoescape=True))\n\n','');p.write_text(s)
 tree=ET.parse(OUT/'backend-full.xml');names=[]
 for c in tree.findall('.//testcase'):
  if c.find('failure') is not None or c.find('error') is not None:names.append(c.attrib['classname'].replace('.','/')+'.py::'+c.attrib['name'])
 env={**os.environ,'QA_TEST_SELECTION':' '.join(names)}
 with (OUT/'backend-baseline.log').open('w') as log:r=subprocess.run([str(ROOT/'backend/.venv/bin/python'),str(ROOT/'docs/interference-ui-acceptance-20261212/run-full-tests.py'),str(base),str(OUT/'backend-baseline.xml')],cwd=ROOT,env=env,stdout=log,stderr=subprocess.STDOUT)
 print('baseline failed cases',len(names),'exit',r.returncode)
