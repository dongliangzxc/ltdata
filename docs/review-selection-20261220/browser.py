"""Run Q1–7 with the isolated fixture and the existing Playwright login/report helpers."""
from pathlib import Path
import os
from qa_browser import browser_options

here = Path(__file__).resolve().parent
base = here.parent/'review-sales-20261220'
out = Path(os.environ['QA_OUTPUT_DIR'])/'selection'
out.mkdir(exist_ok=True, parents=True)
source = (base/'browser.cjs').read_text()
(out/'browser.cjs').write_text(browser_options(source[:source.index("  await check('S01")] +
    (here/'selection.cjs').read_text() + source[source.index('  assert.deepEqual(report.errors,[])'):]))
runner = (base/'browser.py').read_text().replace("('related' if related else 'browser')","'selection'")
runner = runner.replace("fixture / 'server.py'", "here / 'server.py'").replace("suite/'browser.cjs'", "out/'browser.cjs'")
runner = runner.replace('range(240)', 'range(1200)')
exec(compile(runner,str(base/'browser.py'),'exec'))
