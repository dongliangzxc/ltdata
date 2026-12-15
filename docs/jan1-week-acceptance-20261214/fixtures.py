import os
from datetime import date
from pathlib import Path
from openpyxl import Workbook
ROOT=Path(__file__).resolve().parents[2];OUT=Path(os.environ.get('QA_OUTPUT_DIR',str(ROOT/'outputs/jan1-week-20261214')))
headers=['month','week','platform','item_id','item_name','sales_qty','sales_amount','price']
rows=[[None,w,'jd','JAN1-SAME','周度验收耳机',q,q*10,10] for w,q in [(date(2025,12,29),1),(date(2026,12,21),2),(date(2026,12,28),3),(date(2027,1,4),4)]]
for name,data in [('dates.xlsx',rows),('invalid.xlsx',[[202612,'2026W53','jd','INVALID','周度验收耳机',1,10,10]]),('legacy.xlsx',[[202612,2,'jd','JAN1-SAME','周度验收耳机',5,50,10]]),('month.xlsx',[[202612,None,'jd','JAN1-SAME','周度验收耳机',6,60,10]])]:
    b=Workbook();b.active.append(headers)
    for row in data:b.active.append(row)
    b.save(OUT/name)
