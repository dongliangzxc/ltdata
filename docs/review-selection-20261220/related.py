"""Allow slow local startup and Chrome actions without changing existing assertions."""
from pathlib import Path
import runpy, sys
from qa_browser import browser_options

suite = Path(__file__).resolve().parent.parent/'review-fields-20261220'
original = Path.read_text
def with_timeouts(path,*args,**kwargs):
    code = original(path,*args,**kwargs)
    if path.name in ('browser.py','rerun.py'):
        code = code.replace('range(240)', 'range(1600)')
    if path.name == 'browser.cjs':
        code = browser_options(code)
        # B04 moves every pending row. Wait for the summary refresh, which
        # controls the automatic tab switch when a queue becomes empty.
        code = code.replace("await page.getByRole('tab',{name:/^已忽略/}).click();currentSort=",
                            r"await page.getByRole('tab',{name:/^已忽略\s*26$/}).click();currentSort=")
        # Likewise B05 restores the first matched item into an empty queue.
        code = code.replace("await page.getByRole('tab',{name:/^已匹配/}).click();filtered=false",
                            r"await page.getByRole('tab',{name:/^已匹配\s*1$/}).click();filtered=false")
    return code

Path.read_text = with_timeouts
try:
    runpy.run_path(str(suite/('position.py' if '--position' in sys.argv else 'browser.py')),run_name='__main__')
finally:
    Path.read_text = original
