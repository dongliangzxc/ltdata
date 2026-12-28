import os,json,sqlite3
from pathlib import Path
from openpyxl import load_workbook
out=Path(os.environ['QA_OUTPUT_DIR'])
info=json.loads((out/'environment.json').read_text())
with sqlite3.connect(Path(info['runtime'])/'main.db') as db:
    rows=db.execute('select clean_job_id,item_id,match_source,model_id,task_specs from match_results join raw_data on raw_data.id=raw_data_id order by clean_job_id,item_id').fetchall()
    assert rows[0][2]=='task_edit' and rows[1][2]=='task_edit'
    assert rows[21][2]=='previous_edit' and rows[22][2]=='previous_edit'
    assert rows[23][2]!='previous_edit'
    assert rows[21][3:]==rows[0][3:] and rows[22][3:]==rows[1][3:]
    assert db.execute('select count(*) from item_url_mappings').fetchone()[0]==0
    assert db.execute('select model_id from historical_mappings').fetchone()[0]==2
    assert db.execute('select spec_value from model_specs where model_id=1 and spec_name="指静脉开锁"').fetchone()[0]=='支持'
    assert db.execute('select count(*) from attribute_checks').fetchone()[0]==0
    (out/'after.json').write_text(json.dumps(rows,ensure_ascii=False,indent=2))
book=load_workbook(out/'sample.xlsx',read_only=True)
sheet=book.worksheets[0]
head,*values=list(sheet.values)
row=next(r for r in values if '门锁样本-00' in r)
assert row[head.index('指静脉开锁')]=='不支持' and row[head.index('掌静脉开锁')]=='支持'
print('PASS DB isolation, prior month inheritance, no shared writes, rule deletion, XLSX')
