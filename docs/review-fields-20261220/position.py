"""Keep P01–18, adapting only the visible brand label in the current model dialog."""
from pathlib import Path
runner = Path(__file__).resolve().parents[1]/'review-sales-20261220/position.py'
source = runner.read_text().replace("marker = 'const published=await r.json();'", '''browser = browser.replace("getByText('AUDIT（AUDIT）',{exact:true})", "locator('.ant-select-item-option-content').filter({hasText:/^AUDIT(（AUDIT）)?$/})")
marker = 'const published=await r.json();' ''')
exec(compile(source, str(runner), 'exec'))
