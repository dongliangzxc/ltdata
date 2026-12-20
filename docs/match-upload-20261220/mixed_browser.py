import asyncio, json, sqlite3, os
from pathlib import Path
from playwright.async_api import async_playwright

out = Path(__file__).parent / 'evidence'
async def main():
    url = "http://127.0.0.1:5178"
    database = os.environ["DATABASE_URL"].removeprefix("sqlite:///")
    assert "/tmp/luotu-sales-qa-" in database
    def read_test_db():
        with sqlite3.connect("file:" + database + "?mode=ro", uri=True) as db:
            return db.execute("SELECT sales_coefficient, adjusted_price FROM match_results WHERE clean_job_id=1 ORDER BY id").fetchall()
    initial = read_test_db()
    assert initial == [(1500, 100), (1500, 100)]
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, timeout=120000)
        page = await browser.new_page(viewport={"width": 1440, "height": 1100})
        page.set_default_timeout(90000)
        await page.context.tracing.start(screenshots=True, snapshots=True)
        errors = []
        page.on("pageerror", lambda exc: errors.append(str(exc)))
        page.on("response", lambda res: errors.append(res.status) if res.status >= 500 else None)
        await page.goto(url + "/login",wait_until="networkidle")
        await page.get_by_placeholder("用户名").fill("browser_admin")
        await page.get_by_placeholder("密码").fill("BrowserTest-20261217")
        await page.locator('button[type=submit]').click()
        await page.wait_for_function("Boolean(localStorage.getItem('token'))")
        await page.goto(url+"/match-results?job_id=1&category_code=headphone",wait_until="networkidle")
        row = page.locator("tr.ant-table-row").filter(has_text="正常导入测试商品").first
        await row.get_by_placeholder("不调整").last.fill("1001")
        await row.get_by_role("button",name="保 存").last.click()
        await page.get_by_text("已保存调整系数").first.wait_for(timeout=90000)
        before=read_test_db()
        assert before == [(1500,100), (1001,100)]
        upload = page.get_by_role("button",name="批量上传量价")
        modal = page.locator(".ant-modal")
        async def send_csv(content):
            await page.locator('input[type=file]').last.set_input_files({
                'name':'rows.csv','mimeType':'text/csv','buffer':content.encode('utf-8-sig')})
        await upload.click()
        await send_csv('商品链接,销量\n' + 'https://item.jd.com/valid-1.html,abc\n'*575)
        await modal.locator('.ant-pagination-item-115').click()
        await modal.get_by_text('576', exact=True).wait_for()
        assert '销量：abc' in await modal.inner_text()
        assert not await modal.get_by_role('button', name='确认导入').count()
        await page.screenshot(path=out/'last-error.png',full_page=True)
        await page.locator(".ant-modal-footer button").first.click()
        assert read_test_db() == before

        stale = asyncio.Event()
        resume = asyncio.Event()
        finished = asyncio.Event()
        async def hold(route):
            response = await route.fetch()
            stale.set()
            await resume.wait()
            await route.fulfill(response=response)
            finished.set()
        await page.route('**/bulk-update-by-url/preview', hold, times=1)
        await upload.click()
        await send_csv('商品链接,销量\nhttps://item.jd.com/valid-1.html,999\n')
        await asyncio.wait_for(stale.wait(), 60)
        await page.locator(".ant-modal-footer button").first.click()
        await upload.click()
        await send_csv('商品链接,销量,价格\n\nhttps://item.jd.com/valid-1.html,非法销量,88\n,1,2\n')
        await modal.get_by_text('销量不是有效数字',exact=True).wait_for()
        resume.set()
        await asyncio.wait_for(finished.wait(), 60)
        await page.wait_for_load_state("networkidle")
        assert '销量：非法销量' in await modal.inner_text()
        assert '未填写链接' in await modal.inner_text()
        await page.screenshot(path=out/'invalid.png', full_page=True)
        await page.locator(".ant-modal-footer button").first.click()
        assert read_test_db() == before

        async def preview():
            await page.get_by_role("button",name="批量上传量价").click()
            csv = "商品链接,销量,价格\nhttps://item.jd.com/overflow-1.html,2147483648,98.76\nhttps://item.jd.com/valid-1.html,15000,\n"
            await page.locator('input[type=file]').last.set_input_files({"name":"mixed.csv", "mimeType":"text/csv","buffer":csv.encode("utf-8-sig")})
            await page.get_by_text("将仅更新价格",exact=True).wait_for(timeout=90000)
            assert read_test_db() == before
        await preview()
        await page.locator(".ant-modal-footer button").first.click()
        assert read_test_db() == before
        await preview()
        await page.screenshot(path=str(out/"mixed-preview.png"),full_page=True)
        await page.get_by_role("button",name="确认导入").click()
        await page.get_by_text("仅更新了价格",exact=True).wait_for(timeout=90000)
        await page.screenshot(path=str(out/"mixed-confirm.png"),full_page=True)
        after = read_test_db()
        assert after == [(1500,98.76), (1500,100)], after
        assert not errors
        (out/"mixed.json").write_text(json.dumps({"after_single_save":before,"cancel_unchanged":True,"delayed_response_ignored":True,"invalid_576_visible":True,"mixed_result":after,"errors":errors}))
        print(before,after)
        await page.context.tracing.stop(path=out/"mixed-trace.zip")
        await browser.close()
asyncio.run(main())
