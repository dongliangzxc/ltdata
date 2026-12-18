"""Public GET requests only. Do not capture login credentials or business data."""
import json,hashlib,sys
from pathlib import Path
from playwright.sync_api import sync_playwright,expect
out=Path(sys.argv[1])
host='http://39.107.251.184'
manifest=json.loads((out/'frontend-manifest.json').read_text())
with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True)
    page=browser.new_page()
    errors=[]
    resources={}
    page.on('response',lambda r: resources.update({r.url:r}))
    page.on('pageerror',lambda e: errors.append(str(e)))
    page.on('response',lambda r:errors.append(r.status) if r.status>=500 else None)
    page.goto(host+'/login',timeout=90000)
    expect(page.get_by_placeholder('用户名')).to_be_visible()
    page.screenshot(path=out/'production-login.png')
    for name,digest in manifest.items():
        r=resources.get(host+('/login' if name=='index.html' else '/'+name)) or page.request.get(host+'/'+name,headers={'Cache-Control':'no-cache'},timeout=90000)
        assert r.status==200 and hashlib.sha256(r.body()).hexdigest()==digest,name
        if name.startswith('assets/index-') and name.endswith('.js'):
            assert '监控摄像头导出属性为空怎么办' in r.text() and '单目&多目→双目/多目' in r.text()
        print('PUBLIC MATCH',name)
    assert page.request.get(host+'/api/export/jobs').status==401
    assert not errors,errors
    browser.close()
    print('Public login, all assets, new instructions, anonymous access checks passed')
