"""Use existing P01–P18 fixtures, respecting the current whole-task export gate in P16."""
import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[2]
fixture = root / 'docs/clean-position-acceptance-20261213'
evidence = Path(os.environ.get('QA_OUTPUT_DIR', root/'outputs/review-sales-20261220'))
out = evidence / 'position'
out.mkdir(exist_ok=True, parents=True)
assert (evidence/'dist/index.html').is_file()
env = dict(os.environ, QA_SOURCE_ROOT=str(root), QA_OUTPUT_DIR=str(out), QA_REUSE_BUILD='1',
           QA_PORT=os.environ.get('QA_PORT', '18276'), QA_DIST=str(evidence/'dist'))

# Preserve the existing flows. The historical P16 expected unfinished jobs to be downloadable.
browser = (fixture/'browser.cjs').read_text()
marker = 'const published=await r.json();'
assert browser.count(marker) == 1
browser = browser.replace(marker, marker + r"""
const exportButton=page.getByRole('button',{name:/导\s*出$/})
assert.equal(await exportButton.isDisabled(),true)
assert.match(await exportButton.getAttribute('title'),/请先完成整个任务/)
await shot('16-incomplete-blocked')
await open('one','已人工确认')
await page.getByText('筛选总销量',{exact:true}).locator('..').locator('.ant-statistic-content').filter({hasText:/^10$/}).waitFor()
assert.equal(await exportButton.isEnabled(),true)
""")
(out/'browser.cjs').write_text(browser)
checks = (fixture/'check-data.py').read_text().split('for r in mainrows:assert raw')[0]
assert 'allvalues=' in checks and '==eligible' in checks
(out/'check-data.py').write_text(checks + """
expected=raw[ids['rows']['one0']['raw_id']]['item_id']
processed=set().union(*(flatten(ws) for ws in wb.worksheets if ws.title.endswith('-已处理')))
assert expected in processed, (expected,wb.sheetnames)
assert not any(raw[r['raw_data_id']]['item_id'] in allvalues for r in mainrows)
result={'status':'passed','apiSqlRowsCompared':len(rows),'publishedEligibleExactly':len(eligible),'workbookSheets':wb.sheetnames,'completedJobItem':expected}
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(result)
wb.close()
""")
runner = (fixture/'rerun.py').read_text().replace("CODE/'browser.cjs'", "OUT/'browser.cjs'").replace("CODE/'check-data.py'", "OUT/'check-data.py'")
runner = runner.replace('CODE=Path(__file__).resolve().parent;', 'CODE=Path('+repr(str(fixture))+');')
(out/'rerun.py').write_text(runner)
subprocess.run([sys.executable,out/'rerun.py'],cwd=root,env=env,check=True)
