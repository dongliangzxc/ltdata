"""Recheck a finished run's disposable DB independently from manual download comparison."""
import json
import os
import sqlite3
from pathlib import Path

out = Path(os.environ['QA_OUTPUT_DIR'])
env = json.loads((out/'environment.json').read_text())
runtime = Path(env['runtime'])
assert runtime.name.startswith('luotu-model-review-')
ids = env['ids']
xr = ids['xr']['rows'][0]['id']
busy = ids['busy']['rows'][0]['id']
headphone = ids['headphone']['rows'][2]['id']
base = json.loads((out/'data-before.json').read_text())
before = {r['id']:[r['model_id'],r['match_status']] for r in base['matches']}
before[xr] = [ids['models']['vrar_full'],'matched']
before[busy] = [999999,'confirmed']
related = (out/'browser-results.json').exists()
with sqlite3.connect(f"file:{runtime/'main.db'}?mode=ro", uri=True) as db:
    rows = db.execute("SELECT model_code,brand_code,category_code,id FROM models WHERE model_code LIKE 'QA-%' OR model_code='RESIZE-XR' ORDER BY model_code").fetchall()
    codes = {code:mid for code,brand,cat,mid in rows}
    after = {i:[mid,status] for i,mid,status in db.execute('SELECT id,model_id,match_status FROM match_results')}
    expected = before.copy()
    specs = db.execute("SELECT m.model_code,s.spec_name,s.spec_value FROM models m JOIN model_specs s ON m.id=s.model_id WHERE m.model_code LIKE 'QA-%' OR m.model_code='RESIZE-XR' ORDER BY 1,2").fetchall()
    if related:
        assert [r[:3] for r in rows] == [('QA-BATCH','TAB_PH','tablet'),('QA-DEFER','AUDIO','headphone'),
            ('QA-INLINE','INLINE','tablet'),('QA-LAST','PAGE2000','empty'),('QA-SINGLE','HISTORY','vrar')]
        expected[xr] = [codes['QA-SINGLE'],'confirmed']
        expected[headphone] = [codes['QA-DEFER'],'model_pending']
        assert set(specs) == {('QA-SINGLE','产品类型','眼镜'),('QA-INLINE','处理器','芯片'),('QA-INLINE','屏幕尺寸','11')}
        assert db.execute("SELECT category_code FROM brand_categories WHERE brand_code='INLINE'").fetchall() == [('tablet',)]
        assert not db.execute("SELECT 1 FROM brand_categories WHERE brand_code='FREE'").fetchall()
        assert not db.execute("SELECT 1 FROM models WHERE model_code IN ('DENIED','FORBIDDEN')").fetchall()
    else:
        assert [r[:3] for r in rows] == [('RESIZE-XR','AUDIT','vrar')]
        expected[xr] = [codes['RESIZE-XR'],'confirmed']
        assert specs == [('RESIZE-XR','产品类型','眼镜')]
    assert db.execute('SELECT count(*) FROM models').fetchone()[0] == base['counts']['models']+int(related)+len(rows)
    assert expected == after, after
    (out/'independent-sql.json').write_text(json.dumps(dict(rows=rows,specs=specs,before=before,after=after),ensure_ascii=False,indent=2))
    print('SQL passed',len(rows),'created;',len(after),'checked')
