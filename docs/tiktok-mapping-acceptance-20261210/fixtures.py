import sys,csv,json,shutil,os
from pathlib import Path
OUT=Path(__file__).resolve().parent;ROOT=OUT.parents[1];sys.path.insert(0,str(ROOT/'backend'))
from app.services.tiktok import MAPPING
files={}
def write(key,name,rows):
 p=OUT/name
 with p.open('w',encoding='utf-8-sig',newline='') as f:
  w=csv.writer(f);w.writerow(MAPPING)
  for values in rows:w.writerow([values.get(k,'-') for k in MAPPING])
 files[key]=str(p)
def row(item,price,country='MY'):
 return {'商品名称':'验收投影仪','商品ID':item,'商品图片':'https://example.test/a.png','店铺名':'验收店铺','商品售价':price,'国家/地区':country,'商品分类':'投影仪','销量':10,'销售额':222.3 if price=='RM22.23' else 1500,'总销量':99999,'总销售额':999999.99,'TikTok 官网商品详情页':f'https://shop.tiktok.com/view/product/{item}?region={country}','商品状态':'在售'}
write('pair','202607_TK_MY_[投影]_验收.csv',[row('900000000000000001','RM22.23'),row('900000000000000002','RM118.12 - 199.83')])
r=row('900000000000000003','RMNaN');r['商品名称']='';write('invalid','202607_TK_MY_异常.csv',[r])
write('mixed','202607_TK_MY_混合国家.csv',[row('900000000000000004','RM1'),row('900000000000000005','RM2','US')])
sample=Path(os.environ.get('TK_SAMPLE','/Users/linli04/Downloads/商品搜索_TT销量榜_202607-马来西亚.xlsx'))
if not sample.is_file():raise FileNotFoundError('Set TK_SAMPLE to the original FastMoss source workbook')
files['native']=str(sample)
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
w=Workbook();sheet=w.active;sheet.title='rawdata';sheet.append(['渠道','网址','品牌码','型号码','单价'])
for platform,item in [('TikTok','900000000000000001'),('TIKTOK','900000000000000002')]:
 sheet.append([platform,f'https://shop.tiktok.com/view/product/{item}?region=MY','TKQA','TK-QA',None])
p=OUT/'url-mapping-aliases.xlsx';w.save(p);files['url_mapping']=str(p)
(OUT/'fixtures.json').write_text(json.dumps(files,ensure_ascii=False,indent=2))
