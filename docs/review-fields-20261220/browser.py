"""Run the existing disposable service with new workflows and updated reason controls."""
from pathlib import Path
import os
import sys

here = Path(__file__).resolve().parent
root = here.parents[1]
base = root / 'docs/review-sales-20261220'
related = '--related' in sys.argv
batch = '--batch' in sys.argv
suite = root/'docs/sales-amount-sort-acceptance-20261214' if related else base
out = Path(os.environ['QA_OUTPUT_DIR']) / ('batch' if batch else 'related' if related else 'browser')
out.mkdir(exist_ok=True, parents=True)
source = (suite/'browser.cjs').read_text()
source = source.replace("path.resolve(__dirname,'../..')", repr(str(root))).replace(
    "path.resolve(__dirname,'../../docs/使用手册.md')", repr(str(root/'docs/使用手册.md')))
helper = """
async function chooseField(name) {
  await page.locator('.product-search .ant-select-selector').click()
  await page.locator('.ant-select-dropdown:visible').getByText(name,{exact:true}).click()
}
"""
source = helper + source.replace('setDefaultTimeout(10000)', 'setDefaultTimeout(45000)')
if batch:
    source = source[:source.index("  await check('S01")] + (here/'batch.cjs').read_text() + source[source.index('  assert.deepEqual(report.errors,[])'):]
elif related:
    source = source.replace("await page.getByPlaceholder('输入过滤原因关键词').fill", "await chooseField('过滤原因');await page.getByPlaceholder('输入过滤原因关键词').fill")
    source = source.replace("await search('FILTER-AMOUNT-00", "await chooseField('商品名称');await search('FILTER-AMOUNT-00")
else:
    marker = "  await check('S03"
    assert source.count(marker) == 1
    source = source.replace(marker, (here/'fields.cjs').read_text() + '\n' + marker)
    source = source.replace("    await submit('输入过滤原因关键词','不存在')", """    assert.equal(await page.getByPlaceholder('输入过滤原因关键词').count(),0)
    await chooseField('过滤原因')
    assert.equal(await page.getByPlaceholder('输入过滤原因关键词').getAttribute('maxlength'),'500')
    await submit('输入过滤原因关键词','不存在')""")
    source = source.replace("    await submit('搜索宝贝名称','FILTER-AMOUNT-00", """    await chooseField('原品牌')
    await submit('搜索原品牌','QA')
    await chooseField('商品ID')
    await submit('搜索商品ID','main-FILTER')
    await chooseField('商品名称')
    await submit('搜索宝贝名称','FILTER-AMOUNT-00""")
    source = source.replace("    await expectTotal(199)", """    await expectTotal(199)
    await page.getByText('过滤原因：金额排序',{exact:true}).waitFor()
    await shot('05-four-fields')
    await chooseField('原因多词')
    await submit('搜索原因多词','不命中，金额排序')
    await expectTotal(199)
    await page.getByText('原因多词：不命中，金额排序',{exact:true}).waitFor()
    await submit('搜索原因多词','不命中')
    await expectTotal(0)
    await submit('搜索原因多词','不命中，金额排序')
    await expectTotal(199)
    await shot('05-reason-or-and')

    await chooseField('过滤原因')
    await submit('输入过滤原因关键词','不存在')
    await expectTotal(0)
    await page.getByPlaceholder('输入过滤原因关键词').fill('')
    await expectTotal(199)
    await submit('输入过滤原因关键词','金额排序')
    await expectTotal(199)""")
    source = source.replace("    await limited.getByRole('checkbox'", """    const query='&search_filters='+encodeURIComponent(JSON.stringify({item_name:'AMOUNT',brand_raw:'QA'}))
    assert.equal((await api(pending+query,limited)).data.total,26)
    assert.equal((await api('/api/match/'+ids.hidden_job+'/batch-confirm/preview?tab=pending'+query,limited)).status,404)
    assert.equal((await api(archive+query,limited)).data.total,25)
    await limited.getByRole('checkbox'""")
    source = source.replace("    await page.getByRole('textbox',{name:'搜索使用手册'}).fill('已选销量')", """    const box=page.getByRole('textbox',{name:'搜索使用手册'})
    await box.fill('多字段筛选')
    await page.getByText('多字段筛选与批量处理',{exact:true}).waitFor()
    await page.getByText(/不同字段同时满足/).first().waitFor()
    await shot('07-multiple-search')
    await box.fill('已选销量')""")
(out/'browser.cjs').write_text(source)
runner = (base/'browser.py').read_text().replace("suite = fixture if related else here", "suite = Path("+repr(str(suite))+")")
runner = runner.replace("suite/'browser.cjs'", "out/'browser.cjs'")
runner = runner.replace('range(240)', 'range(1600)').replace('timeout=15','timeout=60')
if batch:
    runner = runner.replace("('related' if related else 'browser')", "'batch'").replace("suite/'check-data.py'", "here/'check-batch.py'")
exec(compile(runner, str(base/'browser.py'), 'exec'))
