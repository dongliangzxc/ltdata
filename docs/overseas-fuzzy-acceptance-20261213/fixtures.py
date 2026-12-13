import csv,sys,json,os
from pathlib import Path
CODE=Path(__file__).resolve().parent
ROOT=CODE.parents[1]
OUT=Path(os.environ.get('QA_OUTPUT_DIR', str(ROOT/'outputs/overseas-fuzzy-20261213')))
OUT.mkdir(parents=True,exist_ok=True)
sys.path.insert(0,str(ROOT/'backend'))
from app.services.overseas_templates import MAPPINGS
from app.services.excel_parser import JD_COLUMN_MAP,TM_TB_COLUMN_MAP
from app.services.kuaishou import MAPPING
fixtures={}
def save(key,name,mapping,values,units=False,extra=None):
    columns=[('商品价格 ₫' if key=='shopee' else 'USD实际价格') if units and field=='price' else ('月销额 / VND' if key=='shopee' else 'Listing月销额 USD') if units and field=='sales_amount' else col for col,field in mapping.items()]
    if extra: columns+=list(extra)
    p=OUT/name
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f)
        if key=='amazon':w.writerows([['海外原始明细'],[],['第三行说明']])
        w.writerow(columns)
        for row in values:w.writerow([row.get(field,'') for field in mapping.values()]+(list(extra.values()) if extra else []))
    fixtures[key]=str(p)
def row(platform,item,**kw):
    return dict(platform=platform,month=202609,item_id=item,item_name='验收摄像头',item_image='https://example.test/a.png',item_url='https://example.test/'+item,brand_raw='原始品牌',price=99.5,sales_qty=10,sales_amount=995,**kw)
for platform in MAPPINGS:
    mapping=MAPPINGS[platform][1];r=row(platform,'000123' if platform=='shopee' else 'B0ABC01234')
    if platform=='shopee':r['price']=0;r['sales_amount']=1234567.89
    save(platform,f'202609_{platform}_{"VN" if platform=="shopee" else "US"}_[监控摄像头].csv',mapping,[r],True,{'排名':1})
save('duplicate','202609_shopee_VN_重复表头.csv',MAPPINGS['shopee'][1],[row('shopee','DUP')],False,{'价格(₫)':100})
r=row('shopee','BAD');r['price']='₫100';r['item_name']=''
save('invalid','202609_shopee_VN_异常值.csv',MAPPINGS['shopee'][1],[r],True)
for platform in ['jd','tmall','taobao','douyin']:
    save(platform,f'国内模板回归-{platform}.csv',{col:field for col,field in (JD_COLUMN_MAP if platform=='jd' else TM_TB_COLUMN_MAP).items() if field!='week'},[row(platform,'OLD-'+platform)])
r=row('kuaishou','KS');r['price']='168 - 175';r['item_url']='https://app.kwaixiaodian.com/merchant/shop/detail?id=000777'
save('kuaishou','飞瓜快手_热门商品榜_月榜_智能摄像头_202609.csv',MAPPING,[r])
# Additional independent single-upload and downstream supplement fixtures.
for key, item, country in [('single','000456','MY'),('supplement_auto','000789','VN'),('supplement_selected','000790','VN')]:
    mapping={('MYR商品价格/件' if field=='price' else '当地月销售额 MYR' if field=='sales_amount' else col):field for col,field in MAPPINGS['shopee'][1].items()}
    r=row('shopee',item);r['price']=0.01;r['sales_amount']=0.02
    save(key,f'202609_shopee_{country}_{key}.csv',mapping,[r])
(OUT/'fixtures.json').write_text(json.dumps(fixtures,ensure_ascii=False,indent=2))
