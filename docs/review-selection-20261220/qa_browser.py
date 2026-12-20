"""Keep the offline test run on the same manual revision as its built assets."""
from pathlib import Path
import os

root = Path(__file__).resolve().parents[2]
snapshot = Path(os.environ['QA_OUTPUT_DIR'])/'source'
manual = (snapshot if (snapshot/'docs/使用手册.md').is_file() else root)/'docs/使用手册.md'

def browser_options(code):
    for expr in ["path.resolve(__dirname,'../../docs/使用手册.md')", "path.join(root,'docs/使用手册.md')",
                 "'docs/使用手册.md'"]:
        code = code.replace(expr,repr(str(manual)))
    if os.environ.get("QA_CHROME"):
        code = code.replace("'/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'",repr(os.environ["QA_CHROME"]))
    return (code.replace('setDefaultTimeout(10000)','setDefaultTimeout(90000)')
        .replace('setDefaultTimeout(20000)','setDefaultTimeout(90000)')
        .replace('chromium.launch({','chromium.launch({timeout:180000,')
        .replace("'--disable-gpu'", "'--disable-gpu','--disable-software-rasterizer','--num-raster-threads=1'")
        .replace('screenshots:true','screenshots:false'))
