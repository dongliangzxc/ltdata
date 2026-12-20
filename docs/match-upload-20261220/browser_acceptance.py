"""Playwright acceptance against isolated Vite + FastAPI + SQLite."""
import asyncio
import json
import os
import re
from pathlib import Path
from openpyxl import Workbook, load_workbook
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parent
EVIDENCE = ROOT / "evidence"
FIXTURE = ROOT / "bulk-update-fixture.xlsx"
BASE_URL = "http://127.0.0.1:5178"
API_URL = "http://127.0.0.1:8765"


def make_fixture():
    wb = Workbook()
    ws = wb.active
    ws.append(["商品链接", "销量", "价格"])
    for _ in range(574):
        ws.append(["https://item.jd.com/valid-1.html", 25, None])
    ws.append(["https://item.jd.com/overflow-1.html", 2147483648, None])

    wb.save(FIXTURE)


async def main():
    make_fixture()
    console_errors = []
    page_errors = []
    bad_responses = []
    results = {}

    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True, timeout=120000)
        context = await browser.new_context(viewport={"width": 1440, "height": 1100})
        await context.tracing.start(screenshots=True, snapshots=True, sources=True)
        context.set_default_timeout(90000)
        page = await context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda exc: page_errors.append(str(exc)))
        page.on("response", lambda response: bad_responses.append({"status": response.status, "url": response.url}) if response.status >= 500 else None)

        await page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        await page.get_by_placeholder("用户名").fill("browser_admin")
        await page.get_by_placeholder("密码").fill("BrowserTest-20261217")
        await page.locator('button[type="submit"]').click()
        await page.wait_for_function("Boolean(localStorage.getItem('token'))", timeout=90000)

        await page.goto(f"{BASE_URL}/match-results?job_id=1&category_code=headphone", wait_until="networkidle")
        await page.get_by_text("超限测试商品", exact=True).first.wait_for(timeout=90000)
        await page.get_by_role("button", name="批量上传量价").click()
        async with page.expect_download() as download:
            await page.get_by_role('button', name='下载模板').click()
        await (await download.value).save_as(EVIDENCE / 'template.xlsx')
        assert next(load_workbook(EVIDENCE / 'template.xlsx').active.values) == ('商品链接','销量','价格')
        results['template'] = True
        file_input = page.locator('input[type="file"]').last
        await file_input.set_input_files(FIXTURE)

        await page.locator(".ant-modal strong").filter(has_text="未更新明细").wait_for(timeout=90000)
        await page.get_by_text("超限测试商品", exact=True).first.wait_for()
        await page.get_by_text("上传销量超出数据库可保存范围", exact=False).first.wait_for()
        await page.get_by_text("正常导入测试商品", exact=True).first.wait_for()
        await page.screenshot(path=str(EVIDENCE / "preview-failed-row.png"), full_page=True)
        failed = page.locator(".ant-modal tr.ant-table-row").filter(has_text="超限测试商品")
        text = await failed.inner_text()
        assert all(x in text for x in ["576", "overflow-1", "2147483648", "基数：10", "214748364.8", "将跳过此商品"]), text
        results["preview"] = {
            "file_row": 576,
            "failed_row_visible": True,
            "failed_item_name": "超限测试商品",
            "requested_sales": "2147483648",
            "failure_reason_visible": True,
            "valid_item_previewed": True,
        }

        token = await page.evaluate("localStorage.getItem('token')")
        headers = {"Authorization": f"Bearer {token}"}
        before_response = await context.request.get(
            f"{API_URL}/api/match/reviewed?clean_job_id=1&category_code=headphone",
            headers=headers,
        )
        before_body = await before_response.json()
        before = {item["item_id"]: item["sales_coefficient"] for item in before_body["items"]}
        assert before.get("overflow-1") is None and before.get("valid-1") is None, before
        results["preview_did_not_write"] = True

        await page.get_by_role("button", name="确认导入").click()
        await page.get_by_text("已导入", exact=False).wait_for(timeout=90000)
        post_import_text = await page.locator("body").inner_text()
        (EVIDENCE / "post-import-page.txt").write_text(post_import_text, encoding="utf-8")
        assert "更新 1 条匹配结果" in post_import_text and "跳过 1 行" in post_import_text, post_import_text
        after_import_response = await context.request.get(
            f"{API_URL}/api/match/reviewed?clean_job_id=1&category_code=headphone",
            headers=headers,
        )
        after_import = await after_import_response.json()
        after = {item["item_id"]: item["sales_coefficient"] for item in after_import["items"]}
        assert after.get("valid-1") == 2.5, after
        assert after.get("overflow-1") is None, after
        results["confirmed_import"] = {
            "valid_row_coefficient": after["valid-1"],
            "overflow_row_unchanged": after["overflow-1"] is None,
        }
        await page.screenshot(path=str(EVIDENCE / "after-import.png"), full_page=True)
        await page.locator(".ant-modal-footer button").last.click(force=True)

        await page.get_by_role("button", name="批量调整系数").click()
        # The dialog's sales coefficient input is editable above 999.9999.
        number_inputs = page.locator(".ant-modal input")
        await number_inputs.last.fill("1500")
        await page.get_by_role("button", name="确认调整").click()
        await page.get_by_text("已批量更新 2 条", exact=False).wait_for(timeout=90000)
        after_bulk_response = await context.request.get(
            f"{API_URL}/api/match/reviewed?clean_job_id=1&category_code=headphone",
            headers=headers,
        )
        after_bulk = await after_bulk_response.json()
        bulk_coefficients = {item["item_id"]: item["sales_coefficient"] for item in after_bulk["items"]}
        assert bulk_coefficients == {"overflow-1": 1500.0, "valid-1": 1500.0}, bulk_coefficients
        results["bulk_coefficient_above_old_cap"] = bulk_coefficients
        await page.wait_for_function("""() => {
            const rows = Array.from(document.querySelectorAll('tbody tr.ant-table-row'))
            return rows.length >= 2 && rows.every(row => Number(Array.from(row.querySelectorAll('input[placeholder="不调整"]')).at(-1)?.value) === 1500)
        }""", timeout=15000)
        results["bulk_page_coefficients"] = [1500,1500]
        await page.locator('tbody tr.ant-table-row').first.get_by_placeholder('不调整').last.scroll_into_view_if_needed()
        await page.screenshot(path=str(EVIDENCE / "after-bulk-coefficient.png"), full_page=True)

        async with page.expect_download() as download:
            await page.locator('button').filter(has_text=re.compile(r'^下\s*载$')).click()
        await (await download.value).save_as(EVIDENCE / 'export.xlsx')
        header, *rows = load_workbook(EVIDENCE / 'export.xlsx')['匹配结果'].values
        results['export'] = [[row[header.index(k)] for k in ('商品ID','销量调整系数','调整后销量','调整后销售额')] for row in rows]
        assert sorted(results['export']) == [['overflow-1',1500,15000,15000],['valid-1',1500,15000,30000]], results
        await page.goto(f"{BASE_URL}/match-results?job_id=2&category_code=headphone", wait_until="networkidle")
        await page.get_by_role("button", name="批量上传量价").click()
        many = "商品链接,销量,价格\n" + "".join(
            f"https://item.jd.com/sku-{n}.html,{2147483648 if n == 576 else 15000},88\n" for n in range(2, 800)
        )
        (EVIDENCE / '798.csv').write_text(many, encoding='utf-8-sig')
        async with page.expect_response(lambda r: r.url.endswith('/bulk-update-by-url/preview')) as response:
            await page.locator('input[type=file]').last.set_input_files(EVIDENCE / '798.csv')
        data = await (await response.value).json()
        assert data['rows'] == data['updated_items_total'] == 798 and len(data['updated_items']) == 500
        assert data['failed_items_total'] == 1 and data['failed_items'][0]['upload_row_no'] == 576
        dialog = page.locator('.ant-modal')
        await dialog.get_by_text('将仅更新价格', exact=True).wait_for()
        assert '独立测试商品576' in await dialog.inner_text() and '仅展示前 500 条' in await dialog.inner_text()
        await page.screenshot(path=EVIDENCE/'798-preview.png', full_page=True)
        await page.locator('.ant-modal-footer button').first.click()
        results['798_preview'] = {'will_update':798, 'displayed':500, 'exception':data['failed_items'][0]}
        await page.goto(f"{BASE_URL}/manual", wait_until="networkidle")
        await page.get_by_label("搜索使用手册").fill("销量系数范围与批量导入失败行")
        await page.locator("#results").get_by_text("销量系数范围与批量导入失败行", exact=True).wait_for(timeout=90000)
        async with page.expect_download() as event:
            await page.get_by_role("button", name="下载完整手册").click()
        await (await event.value).save_as(EVIDENCE / "manual.md")
        assert (EVIDENCE / "manual.md").read_bytes() == (Path(os.environ["QA_SOURCE"])/"docs/使用手册.md").read_bytes()
        assert "部分更新不计入跳过行数" in await page.locator("#results").inner_text()
        results["manual_search_download_match"] = True
        await page.locator("#results").screenshot(path=str(EVIDENCE / "manual.png"))
        await page.goto(f"{BASE_URL}/login", wait_until="networkidle")
        restricted = await browser.new_page()
        await restricted.goto(f"{BASE_URL}/login",wait_until="networkidle")
        await restricted.get_by_placeholder("用户名").fill("browser_limited")
        await restricted.get_by_placeholder("密码").fill("BrowserTest-20261217")
        await restricted.locator('button[type="submit"]').click()
        await restricted.wait_for_function("Boolean(localStorage.getItem('token'))", timeout=90000)
        auth = {"Authorization":"Bearer "+await restricted.evaluate("localStorage.getItem('token')")}
        restricted_preview = await restricted.request.post(f"{API_URL}/api/match/reviewed/bulk-update-by-url/preview", headers=auth, multipart={
            "clean_job_id":"1","file":{"name":"restricted.xlsx","mimeType":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet","buffer":FIXTURE.read_bytes()}})
        limited = await restricted_preview.json()
        assert limited["updated_count"] == limited["matched_urls"] == 0
        assert all(not r.get("item_name") for r in limited["failed_items"])
        assert limited["failed_items_total"] == 575 and len(limited["failed_items"]) == 575
        results["limited_user_no_product_data"] = True
        await restricted.close()
        results["console_errors"] = console_errors
        results["page_errors"] = page_errors
        results["server_error_responses"] = bad_responses
        assert not page_errors, page_errors
        assert not bad_responses, bad_responses
        await context.tracing.stop(path=str(EVIDENCE / "playwright-trace.zip"))
        await browser.close()

    (EVIDENCE / "browser-results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    asyncio.run(main())
