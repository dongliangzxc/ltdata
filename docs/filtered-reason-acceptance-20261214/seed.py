"""Prepare reason snapshots only in the disposable browser database."""
import os,json,sqlite3
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/filtered-reason-20261214/browser'))
env=json.loads((OUT/'environment.json').read_text());runtime=Path(env['runtime']);assert runtime.name.startswith('luotu-filtered-recovery-')
with sqlite3.connect(runtime/'main.db') as c:
    c.row_factory=sqlite3.Row
    for i,row in enumerate(env['ids']['filtered']):
        reason=None if i==0 else '命中规则「儿童1」：商品名称不包含 [儿童]' if i<22 else '命中规则「价格」：价格 < 100；100%_off' if i==22 else '命中干扰链接库：https://example.test/item'
        c.execute('UPDATE filtered_items SET matched_reason=? WHERE id=?',(reason,row['id']))
    c.execute('UPDATE filtered_items SET matched_reason=? WHERE id=?',('命中干扰链接库：only-archive',env['ids']['delivery_filtered']))
    c.commit()
    before={t:[dict(r) for r in c.execute(f'SELECT * FROM {t} ORDER BY id')] for t in ['raw_data','cleaned_data','filtered_items','match_results','match_result_attrs','match_result_extra_values','clean_jobs']}
(OUT/'data-before.json').write_text(json.dumps(before,ensure_ascii=False,indent=2))
