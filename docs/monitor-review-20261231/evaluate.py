"""Verify browser downloads, then run 300 synthetic scenarios against a private copy."""
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
from time import perf_counter
from openpyxl import load_workbook

out = Path(os.environ["QA_OUTPUT_DIR"])
demo = Path(json.loads((out/"environment.json").read_text())["runtime"])
assert demo.name.startswith("monitor-demo-")
run = Path(tempfile.mkdtemp(prefix="monitor-validation-"))
with sqlite3.connect((demo/'main.db').as_uri()+'?mode=ro', uri=True) as source, sqlite3.connect(run/'qa.db') as dest:
    source.backup(dest)
    rows = dest.execute("SELECT match_status, model_id FROM match_results WHERE clean_job_id=1 ORDER BY id").fetchall()
    assert rows == [('pending',None)]*3 + [('disputed',1),('matched',4),('disputed',1),('matched',1)]
    assert dest.execute("SELECT count(*) FROM historical_mappings").fetchone()[0] == 4
    assert dest.execute("SELECT count(*) FROM item_url_mappings").fetchone()[0] == 0
with sqlite3.connect((demo/'analytics.db').as_uri()+'?mode=ro', uri=True) as ad:
    assert ad.execute("SELECT country_code,sales_qty FROM published_items WHERE item_id='201' ORDER BY country_code").fetchall() == [('CN',10),('DE',30)]
for filename, expected in [('monthly', None), ('reconcile', 12000)]:
    ws = load_workbook(out/(filename+'.xlsx')).active
    assert '市场 CN' in ws['A2'].value and '缺销额1条' in ws['A2'].value and '50.0%' in ws['A2'].value
    assert ws['E5'].value == 15 and ws['G5'].value == expected
    assert ('仅供对账' in ws['A2'].value) == (filename == 'reconcile')
header, row = load_workbook(out/'workbench.xlsx').active.values
record = dict(zip(header, row))
assert (record['国家/地区'], record['销量'], record['型号代码'], record['attr_刷新率']) == ('DE',30,'U32K','144Hz')

os.environ.update(DATABASE_URL=f"sqlite:///{run}/qa.db", ANALYTICS_DATABASE_URL=f"sqlite:///{run}/analytics.db",
    UPLOAD_DIR=str(run/'uploads'), EXPORT_DIR=str(run/'exports'), CLEAN_BACKGROUND_ENABLED='false',
    TRANSLATION_ENABLED='false', LLM_ENABLED='false', OPENCODE_API_KEY='')
sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'backend'))
from app.models.database import SessionLocal
from app.models.schemas import (User, CleanJobRecord, RawDataRecord, CleanedDataRecord, MatchResult,
                                MatchResultCandidate, HistoricalMapping)
from app.services.monitor_assist import review_page
from app.services.matcher import run_match
from app.services.publisher import run_publish
from app.models.analytics_db import AnalyticsSession, PublishedItem

titles = [('M27Q 27英寸 2K 165Hz',1), ('M27Q Pro 180Hz 27寸',2), ('M32Q 32英寸 2K',3),
          ('U32K 32寸 4K 144Hz',4), ('S27Q 2K 100Hz',5), ('M27Q-PRO 180Hz',2),
          ('Ｍ３２Ｑ 165赫兹',3), ('27英寸 2K',None), ('M27Q 显示器支架',None), ('M27Q 240Hz',None)]
history = ['M27Q 27英寸', 'M27Q 2K 165Hz', 'M27Q 27寸 165赫兹', 'Ｍ２７Ｑ 2K',
           'M32Q 32英寸', 'M27Q Pro 180Hz', 'M27Q 240Hz', 'M27Q 4K', 'M27Q 显示器支架', 'M27Q 27寸']
report = {}
with SessionLocal() as db:
    for group, mode in enumerate(['no_candidates','with_candidates','history']):
        job = CleanJobRecord(category_code="monitor", file_ids=[1], status="done", row_in=100, row_out=100)
        db.add(job)
        db.flush()
        jid = job.id
        for i in range(100):
            sku = str(10000+group*100+i)
            j = i % 10
            title = history[j] if group==2 else titles[j][0]
            brand = '另一品牌' if group==2 and j==9 else '星川'
            data = dict(platform='jd', item_id=sku, month=202612, country_code='CN', brand_raw=brand,
                        item_name=f'{brand} {title} 显示器 套餐 {i//10+1}', sales_qty=1, sales_amount=1000)
            raw = RawDataRecord(file_id=1, **data)
            db.add(raw)
            db.flush()
            db.add(CleanedDataRecord(raw_data_id=raw.id, clean_job_id=jid, **data))
            if group == 2:
                db.add(HistoricalMapping(platform='jd', item_id=sku, item_name='星川 M27Q', item_name_norm='星川 M27Q',
                    month='2026-11', year=2026, month_num=11, model_id=1, model_code='M27Q',
                    category_code='monitor', match_key_type='item_id', import_batch='synthetic', raw_payload={'标题':'星川 M27Q'}))
                continue
            mr = MatchResult(clean_job_id=jid, raw_data_id=raw.id, model_id=1 if group else None,
                            match_status='text_only' if group else 'pending', matched_by='auto', brand_identified=1)
            db.add(mr)
            db.flush()
            if group:
                db.add(MatchResultCandidate(match_result_id=mr.id, model_id=1, rank=1, score=90, match_source='s1'))
        db.commit()
        if group==2:
            run_match(db, jid)
        started = perf_counter()
        items = [row for page in range(1,11) for row in
                 review_page(db, db.get(User,1), jid, 'history' if group==2 else 'pending', page)['items']]
        assert len({row['id'] for row in items}) == 100
        report[mode] = dict(rows=100, seconds=round(perf_counter()-started,2))
        assert all(len(i['choices']) <= 3 for i in items)
        if group == 2:
            conflicts = sum(row['status']=='disputed' for row in items)
            assert all((r['status']=='disputed') == bool(r['conflict']) for r in items)
            assert conflicts == 60
            reviewed = db.query(MatchResult, RawDataRecord).join(
                RawDataRecord, MatchResult.raw_data_id == RawDataRecord.id).filter(MatchResult.clean_job_id == jid)
            for decision, product in reviewed:
                assert decision.match_status == ('disputed' if int(product.item_id) % 10 >= 4 else 'matched')
            with AnalyticsSession() as ad:
                assert run_publish(db,ad,jid)['published_count'] == 40
                actual = {item.item_id for item in ad.query(PublishedItem).filter_by(clean_job_id=jid)}
                assert actual == {str(10200+i) for i in range(100) if i%10 < 4}
            report[mode].update(disputed=conflicts, published=40)
        else:
            hit = unsafe = selectable = 0
            for i, row in enumerate(items):
                target = titles[i%10][1]
                choices = row['choices']
                hit += target in [c['id'] for c in choices]
                selectable += any(c['id'] == target and not c['issue'] for c in choices)
                unsafe += any(not c['issue'] and c['id'] != target for c in choices)
            report[mode].update(explicit=70, top3=hit, correct_selectable=selectable, wrong_selectable=unsafe)
            assert hit == selectable == 70 and unsafe == 0, report[mode]
        print(mode,report[mode])
(out/'synthetic.json').write_text(json.dumps(report, indent=2))
