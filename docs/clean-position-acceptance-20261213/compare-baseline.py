"""Reconstruct only this change's pre-fix UI on the frozen workspace; do not edit checkout."""
import os,shutil,subprocess,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=ROOT/'outputs/clean-position-20261213';SNAP=OUT/'source-snapshot';BASE=OUT/'before-position';BASE.mkdir(exist_ok=True)
for folder in ['frontend/src','frontend/scripts','docs','backend/alembic']:
 shutil.copytree(SNAP/folder,BASE/folder,dirs_exist_ok=True)
for filename in ['package.json','package-lock.json']:
 if (SNAP/'frontend'/filename).exists():shutil.copy2(SNAP/'frontend'/filename,BASE/'frontend'/filename)
if not (BASE/'frontend/node_modules').exists():(BASE/'frontend/node_modules').symlink_to(ROOT/'frontend/node_modules',target_is_directory=True)
p=BASE/'frontend/src/pages/Match/index.tsx';s=p.read_text().replace("import { nextReviewPosition } from './utils/reviewPosition'\n",'')
a=s.index('  const reviewQueryKey =');b=s.index('  const [selectedFilteredId',a);s=s[:a]+s[b:]
s=s.replace('}).then(r => ({ ...r.data, reviewQueryKey }))','}).then(r => r.data)')
a=s.index('    // A previous page/task response');b=s.index('    const items = pendingData?.items ?? []',a);s=s[:a]+s[b:]
s=s.replace('[activeTab, pendingData, selectedReviewId, rerunningRules, reviewQueryKey, reviewLocationKey, reviewNavigation, page]','[activeTab, pendingData, selectedReviewId, rerunningRules]')
a=s.index('  useEffect(() => {\n    if (selectedReviewId == null)');b=s.index('  useEffect(() => {',a+20);s=s[:a]+s[b:]
s=s.replace('    // Finishing the last row must show the empty current queue, rather than\n    // switch to another status and appear to jump back to its first record.\n    if (completedReviewQueueRef.current === reviewQueueKey) return\n','').replace('[summary, activeTab, filteredData?.total, rerunningRules, reviewQueueKey]','[summary, activeTab, filteredData?.total, rerunningRules]')
a=s.index('  const refreshReviewWorkbench =');b=s.index('  const doSearchCleanTasks',a)
s=s[:a]+'''  const selectNextReview = (matchId: number) => {
    const items = pendingData?.items ?? []
    const index = items.findIndex((item: PendingItem) => item.id === matchId)
    const next = items[index + 1] ?? items[index - 1] ?? null
    setSelectedReviewId(next?.id ?? null)
    if (!next) setReviewDetail(null)
  }

  const refreshReviewWorkbench = (matchId: number) => {
    selectNextReview(matchId)
    refreshPending()
    fetchSummary()
  }

'''+s[b:]
a=s.index('  const refreshCurrentJobState =');s=s[:a]+'''  const refreshReviewDetailInPlace = async (matchId: number) => {
    refreshPending()
    fetchSummary()
    setReviewDetailLoading(true)
    try {
      const res = await getMatchReviewDetail(matchId)
      setReviewDetail(res.data)
      setSelectedReviewId(matchId)
      setReviewReason(res.data.dispute_reason || res.data.review_note || '')
    } finally {
      setReviewDetailLoading(false)
    }
  }

'''+s[a:]
s=s.replace('      await refreshReviewWorkbench(matchId)','      await refreshReviewDetailInPlace(matchId)\n      fetchSummary()').replace('                          data-review-id={item.id}\n','');p.write_text(s)
for filename in ['index.recent-model.test.cjs','index.dispute.test.cjs']:
 p=BASE/'frontend/src/pages/Match'/filename;t=p.read_text();t=t.replace('refreshReviewWorkbench: async () => {}','refreshReviewDetailInPlace: async () => {}').replace('refreshReviewWorkbench:async()=>{}','refreshReviewDetailInPlace:async()=>{}');p.write_text(t)
p=BASE/'frontend/src/pages/Manual/content.json';data=json.loads(p.read_text())
def remove_note(value):
 if isinstance(value,dict):
  for k,v in value.items():
   if isinstance(v,list):value[k]=[remove_note(x) for x in v if not (isinstance(x,str) and x.startswith('单条确认、修改型号、候选选用'))]
   else:remove_note(v)
 elif isinstance(value,list):
  for v in value:remove_note(v)
 return value
p.write_text(json.dumps(remove_note(data),ensure_ascii=False,indent=2)+'\n')
NODE='/Users/linli04/.local/nodejs/node-v20.19.0-darwin-arm64/bin/node'
with (OUT/'baseline-manual.log').open('w') as log:subprocess.run([NODE,BASE/'frontend/scripts/sync-manual.mjs'],stdout=log,stderr=subprocess.STDOUT,check=True)
with (OUT/'before-position-red.log').open('w') as log:red=subprocess.run([NODE,BASE/'frontend/src/pages/Match/index.position.test.cjs'],stdout=log,stderr=subprocess.STDOUT)
assert red.returncode!=0,'The regression must reject the pre-fix page'
p=BASE/'frontend/src/pages/Match/index.position.test.cjs';p.rename(p.with_name('index.position.red.cjs'))
with (OUT/'baseline-frontend-run.log').open('w') as log:result=subprocess.run([ROOT/'backend/.venv/bin/python',ROOT/'docs/clean-position-acceptance-20261213/run-tests.py','--frontend'],env={**os.environ,'QA_SOURCE_ROOT':str(BASE),'QA_OUTPUT_DIR':str(OUT/'baseline-tests')},stdout=log,stderr=subprocess.STDOUT)
print('Pre-fix frontend complete:',result.returncode,'regression fails as expected:',red.returncode)
