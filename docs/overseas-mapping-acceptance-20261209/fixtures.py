import csv,sys,json
from pathlib import Path
OUT=Path(__file__).resolve().parent
sys.path.insert(0,str(OUT.parents[1]/'backend'))
from app.services.overseas_templates import MAPPINGS
from app.services.excel_parser import JD_COLUMN_MAP,TM_TB_COLUMN_MAP
from app.services.kuaishou import MAPPING
fixtures={}
def save(key,name,mapping,values,units=False,extra=None):
    columns=[col+'(₫)' if units and field in {'price','sales_amount'} else col for col,field in mapping.items()]
    if extra: columns+=list(extra)
    p=OUT/name
    with p.open('w',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f);w.writerow(columns)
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
(OUT/'fixtures.json').write_text(json.dumps(fixtures,ensure_ascii=False,indent=2))
