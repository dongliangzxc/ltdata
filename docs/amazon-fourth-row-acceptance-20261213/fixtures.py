import os
import sys,csv,json
from pathlib import Path
CODE=Path(__file__).resolve().parent;ROOT=CODE.parents[1];sys.path.insert(0,str(ROOT/'backend'))
OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/amazon-fourth-row-20261213')))
files={}
from app.services.excel_parser import JD_COLUMN_MAP,TM_TB_COLUMN_MAP
from app.services.kuaishou import MAPPING as KS_MAPPING
from app.services.overseas_templates import MAPPINGS as OVERSEAS
for platform in ['shopee','amazon','jd','tmall','taobao','douyin','kuaishou']:
 mapping=OVERSEAS[platform][1] if platform in OVERSEAS else KS_MAPPING if platform=='kuaishou' else JD_COLUMN_MAP if platform=='jd' else TM_TB_COLUMN_MAP
 mapping={col:field for col,field in mapping.items() if field!='week'}
 name=(f'202609_{platform}_{"US" if platform=="amazon" else "VN"}_[监控摄像头].csv' if platform in OVERSEAS else '飞瓜快手_热门商品榜_月榜_智能摄像头_202609.csv' if platform=='kuaishou' else f'国内模板回归-{platform}.csv')
 values={'platform':platform,'month':202609,'item_id':'OLD-'+platform,'item_name':'验收摄像头','item_image':'https://example.test/x','item_url':'https://app.kwaixiaodian.com/merchant/shop/detail?id=000777' if platform=='kuaishou' else 'https://example.test/'+platform,'brand_raw':'原始品牌','price':'168 - 175' if platform=='kuaishou' else 99.5,'sales_qty':10,'sales_amount':995}
 p=OUT/name
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(mapping);w.writerow([values.get(field,'') for field in mapping.values()])
 files[platform]=str(p)

from openpyxl import Workbook
import importlib.util,shutil
spec=importlib.util.spec_from_file_location('header_test',ROOT/'backend/tests/test_amazon_report_header.py')
test=importlib.util.module_from_spec(spec);spec.loader.exec_module(test)
for key,number in [('report',4),('limit',21)]:
 files[key]=str(test.report(OUT/f'202609_amazon_US_{key}.xlsx',number,broken_dimension=True,active_trend=True))
files['native']=str(OUT/'202609_亚马逊_美国_空气净化器.xlsx');shutil.copyfile(OUT/'original.xlsx',files['native'])
fields=['platform','month','item_id','item_name','sales_qty','sales_amount','price','item_url']
w=Workbook();sheet=w.active;sheet.append(fields);sheet.append(['amazon',202609,'SUPP-HEADER','验收补充净化器',2,199,99.5,'https://www.amazon.com/dp/SUPP-HEADER']);w.save(OUT/'supplement.xlsx');files['supplement']=str(OUT/'supplement.xlsx')
from app.services.tiktok import MAPPING as TK
p=OUT/'202607_TK_MY_投影.csv'
with p.open('w',encoding='utf-8-sig',newline='') as f:
 writer=csv.writer(f);writer.writerow(TK);values={'商品名称':'验收投影仪','商品ID':'900000000000000001','商品售价':'RM22.23','国家/地区':'MY','商品分类':'投影仪','销量':10,'销售额':222.3,'TikTok 官网商品详情页':'https://shop.tiktok.com/view/product/900000000000000001?region=MY'};writer.writerow([values.get(col,'-') for col in TK])
files['tiktok']=str(p)
(OUT/'fixtures.json').write_text(json.dumps(files,ensure_ascii=False,indent=2))

# New fourth-row formats have arbitrary/multicolumn preambles and unique IDs.
spec=importlib.util.spec_from_file_location('fourth_test',ROOT/'backend/tests/test_amazon_fourth_row.py')
fourth=importlib.util.module_from_spec(spec);spec.loader.exec_module(fourth)
for suffix in ['xlsx','xls','csv']:
 values=list(fourth.VALUES);values[0]='FOURTH-'+suffix;values[1]='验收第四行商品-'+suffix
 files['fourth_'+suffix]=str(fourth.fixture(OUT/f'202609_amazon_US_fourth-{suffix}.{suffix}',values=values))
values=list(fourth.VALUES);values[0]='FOURTH-WARNING';values[7]='--'
files['fourth_warning']=str(fourth.fixture(OUT/'202609_amazon_US_fourth-warning.xlsx',values=values))
(OUT/'fixtures.json').write_text(json.dumps(files,ensure_ascii=False,indent=2))
