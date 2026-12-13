"""Check real downloaded workbooks and isolated persisted task/export/publication data."""
import json, os, sqlite3
from pathlib import Path
from openpyxl import load_workbook
ROOT=Path(os.environ.get('QA_SOURCE_ROOT',Path(__file__).resolve().parents[2]))
OUT=Path(os.environ.get('QA_OUTPUT_DIR',ROOT/'outputs/export-completion-20261213'))
env=json.loads((OUT/'environment.json').read_text()); ids=env['ids'];runtime=Path(env['runtime']);result={'workbooks':{},'sql':{}}
for name in ['completed','limited-completed','last-pending-resolved','model-approved','reviewed-completed','reviewed-ui-completed','model-review']:
    wb=load_workbook(OUT/(name+'.xlsx'),read_only=True,data_only=True)
    sheets={sheet.title:[list(row) for row in sheet.values] for sheet in wb}
    assert sheets and all(len(rows)>1 for rows in sheets.values()),name
    if name not in ['model-review']:
        assert not any('待' in title or '争议' in title for title in sheets),name
    if name in ['completed','limited-completed']:
        table=sheets['监控摄像头-已处理']; headers=table[0];rows=table[1:]
        assert len(rows)==5 and '已排除' in sheets and '已忽略' in sheets and '干扰项过滤' in sheets
        for row in rows:
            data=dict(zip(headers,row));assert data['型号']=='完整型号';assert data['产品系列']=='成品系列';assert data['清晰度']=='4K';assert data['入库品牌']=='验收品牌'
    if name=='last-pending-resolved':
        table=sheets['监控摄像头-已处理'];assert len(table)==3;assert all(dict(zip(table[0],row))['型号']=='完整型号' for row in table[1:])
    result['workbooks'][name]={'sheets':list(sheets),'rows':{title:len(rows)-1 for title,rows in sheets.items()}}
    wb.close()
with sqlite3.connect(runtime/'main.db') as db:
    for key in ['unidentified','pending','url','attrs','model','dispute','invalid','done','transition']:
        counts=dict(db.execute('SELECT match_status,COUNT(*) FROM match_results WHERE clean_job_id=? GROUP BY match_status',(ids['jobs'][key],)))
        result['sql'][key]=counts
    assert result['sql']['transition']['pending']==1
    assert result['sql']['model']=={'confirmed':2}
    assert result['sql']['attrs']['attrs_pending']==1
    assert result['sql']['done']['ai_confirmed']==1
    jobs=db.execute('SELECT status,COUNT(*) FROM export_jobs GROUP BY status').fetchall();result['sql']['export_jobs']=jobs
    assert dict(jobs).get('done')==5, jobs  # four valid new files + seeded legacy file
with sqlite3.connect(runtime/'analytics.db') as db:
    published=db.execute('SELECT COUNT(*) FROM published_items WHERE clean_job_id=?',(ids['jobs']['done'],)).fetchone()[0]
    assert published==5;result['sql']['published_count']=published
assert (OUT/'downloaded-manual.md').read_text()==(ROOT/'docs/使用手册.md').read_text()
(OUT/'data-check.json').write_text(json.dumps(result,ensure_ascii=False,indent=2))
print(json.dumps(result,ensure_ascii=False))
