import io,json,re,sqlite3,time
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
from openpyxl import load_workbook
out=Path(__file__).resolve().parent
cfg=json.loads((out/'environment.json').read_text())
base=cfg['url']
assert re.fullmatch(r'http://127\.0\.0\.1:\d+',base)
db=sqlite3.connect(Path(cfg['runtime'])/'main.db')
def sql(statement):return db.execute(statement).fetchall()
def snapshot():return [sql(f'SELECT * FROM {table} ORDER BY id') for table in ['raw_data','clean_jobs','dispatch_batches','dispatch_items','match_results','clean_job_items','upload_files','cleaned_data']]
def wait_done(count):
    for _ in range(100):
        result=sql("SELECT status,row_in,row_out,error_msg FROM clean_jobs WHERE id=301")
        if result==[('reviewing',count,count,None)]:return
        time.sleep(.15)
    raise AssertionError(result)
def sheet(*keys):
    data='item_id,item_name,sales_qty,sales_amount,price\n'+''.join(f'{key},上传标题{key},3,300,100\n' for key in keys)
    return {'name':'qa.csv','mimeType':'text/csv','buffer':data.encode()}
errors=[]
api='/api/clean/tasks/301/supplement'
with sync_playwright() as pw:
    b=pw.chromium.launch(headless=True)
    def login(user):
        ctx=b.new_context(viewport={'width':1800,'height':1150})
        p=ctx.new_page()
        p.on('pageerror',lambda e:errors.append(str(e)))
        p.on('response',lambda r:errors.append((r.status,r.url)) if r.status>=500 else None)
        p.set_default_timeout(18000)
        p.goto(base+'/login')
        p.get_by_placeholder('用户名').fill(user)
        p.get_by_placeholder('密码').fill('TestLocal301!')
        p.get_by_role('button',name=re.compile('登\\s*录')).click()
        p.wait_for_url(lambda u:'/login' not in u)
        return ctx,p,{'Authorization':'Bearer '+p.evaluate("localStorage.getItem('token')")}
    ctx,p,h=login('qa_admin')
    ctx.tracing.start(screenshots=True,snapshots=True)
    def submit(keys,code):
        p.locator('.ant-modal:visible input[type=file]').set_input_files(sheet(*keys))
        with p.expect_response(lambda r:r.url.endswith(api) and r.request.method=='POST') as info:
            p.locator('button').filter(has_text='上传并提交').click()
        r=info.value
        assert r.status==code,(r.status,r.text()[:250])
        return r.json()
    clean=base+'/clean?category_code=projector&month=202610&platform=tmall'
    def open_dialog():
        p.goto(clean)
        p.locator('button').filter(has_text='补充数据').first.click()
    try:
        before=snapshot()
        assert p.request.post(base+api,multipart={'file':sheet('QA0002')}).status==401
        for who,status in [('qa_other',404),('qa_data',403),('qa_work',403)]:
            alt,page,headers=login(who)
            r=page.request.post(base+api,headers=headers,multipart={'file':sheet('QA0002','QA0006')})
            assert r.status==status,(who,r.status,r.text()[:150])
            if who=='qa_other':
                page.goto(base+'/clean?category_code=tablet')
                page.get_by_text('清洗任务',exact=True).first.wait_for()
                expect(page.locator('button').filter(has_text='补充数据')).to_have_count(0)
            alt.close()
        assert before==snapshot()
        print('PASS denied: 401/404/403/403, restricted page, no writes')
        open_dialog()
        with p.expect_download() as d:p.locator('button').filter(has_text='下载示例').click()
        d.value.save_as(out/'示例.xlsx')
        book=load_workbook(out/'示例.xlsx')
        assert '复用原始记录' in str(list(book['填写说明'].values))
        for idx,key in enumerate(['QA0002','QA0003'],2):
            book.worksheets[0].cell(idx,1).value=key
        book.save(out/'两条.xlsx')
        p.locator('.ant-modal:visible input[type=file]').set_input_files(out/'两条.xlsx')
        with p.expect_response(lambda r:r.url.endswith(api)) as info:
            p.locator('button').filter(has_text='上传并提交').click()
        r=info.value
        assert r.status==200,r.text()[:300]
        data=r.json()['data']
        assert (data['reused_rows'],data['inserted_rows'],data['appended_items'],data['file_id'],data['match_status'])==(2,0,2,None,'queued')
        expect(p.locator('.ant-modal:visible')).to_contain_text('复用原始记录 2 条')
        p.screenshot(path=out/'复用.png')
        wait_done(3)
        assert before[0]==snapshot()[0] and before[4]==snapshot()[4][:1]
        assert sql('select dispatched_rows,unmatched_rows from dispatch_batches')==[(4,1)]
        print('PASS template, 2 reused, old rows preserved, worker 1 -> 3')
        saved=snapshot()
        open_dialog()
        assert '当前任务' in submit(['QA0002','QA0003'],400)['detail']
        expect(p.locator('.ant-message')).to_contain_text('当前任务')
        p.screenshot(path=out/'重复.png')
        assert saved==snapshot()
        print('PASS duplicate 400, unchanged')
        alt,page,headers=login('qa_work')
        r=page.request.post(base+api,headers=headers,multipart={'file':sheet('QA0004')})
        assert r.status==200,r.text()[:180]
        wait_done(4)
        alt.close()
        open_dialog()
        data=submit(['QA0005','QA0006','QA0005','QA0001'],200)['data']
        assert [data[k] for k in ['inserted_rows','reused_rows','appended_items','duplicate_rows']]==[1,1,2,2]
        expect(p.locator('.ant-modal:visible')).to_contain_text('重复跳过 2 条')
        p.screenshot(path=out/'混合.png')
        wait_done(6)
        assert sql("select count(distinct raw_data_id),count(*) from match_results")==[(6,6)]
        assert sql('select count(*) from raw_data')==[(6,)] and snapshot()[4][:1]==before[4]
        print('PASS processing-only user reuses dispatched source, mixed 1+1+2, no duplicate')
        for path in ['/api/dispatch/batches/1/unmatched','/api/clean/tasks/301/completion']:
            r=p.request.get(base+path,headers=h)
            assert r.status==200,r.text()[:200]
            assert r.json().get('total',r.json().get('new_items'))==0 and not r.json().get('missing_results')
        r=p.request.get(base+'/api/dispatch/batches/1/export?category_code=projector',headers=h)
        assert r.status==200,r.status
        (out/'分发.xlsx').write_bytes(r.body())
        rows=list(load_workbook(io.BytesIO(r.body())).active.values)
        assert len(rows)==6 and '原始标题2' in str(rows) and '上传标题' not in str(rows)
        assert p.request.delete(base+'/api/upload/files/1',headers=h).status==400
        print('PASS unmatched, completion both zero, dispatch export 5 originals, delete protected')
        print('states',sql('select raw_data_id,match_status,brand_identified from match_results'))
        p.goto(base+'/match?job_id=301')
        p.get_by_role('tab',name=re.compile('^未识别品牌' if sql('select brand_identified from match_results where raw_data_id=2')[0][0]==0 else '^待确认')).click()
        p.locator('.ant-select-selection-item:visible').filter(has_text='商品名称').first.click()
        p.locator('.ant-select-dropdown:visible').get_by_text('商品ID',exact=True).click()
        search=p.get_by_placeholder('搜索商品ID')
        search.fill('QA0002 QA0003')
        search.press('Enter')
        expect(p.locator('[data-review-id]')).to_have_count(2)
        expect(p.locator('body')).to_contain_text('原始标题2')
        p.screenshot(path=out/'复核.png')
        print('PASS review search two IDs')
        p.goto(base+'/manual')
        p.get_by_label('搜索使用手册').fill('复用原始记录')
        expect(p.locator('.manual-body')).to_contain_text('提示已存在但搜不到怎么办')
        with p.expect_download() as d:p.get_by_role('button',name='下载完整手册').click()
        d.value.save_as(out/'下载手册.md')
        assert (out/'下载手册.md').read_bytes()==(out.parents[1]/'docs/使用手册.md').read_bytes()
        p.screenshot(path=out/'手册.png')
        print('PASS manual search and byte-identical download')
        assert not errors,errors
        print('PASS no page errors or server 5xx')
    finally:
        print('errors',errors)
        p.screenshot(path=out/'last.png')
        ctx.tracing.stop(path=out/'trace.zip')
        b.close()
