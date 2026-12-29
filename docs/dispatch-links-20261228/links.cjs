const { chromium } = require(process.env.QA_PLAYWRIGHT ||
  require('node:os').homedir() + '/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright')
const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const output = file => path.join(process.argv[2], file)
const { url, ids } = JSON.parse(fs.readFileSync(output('environment.json')))
assert.match(url, /^http:\/\/127\.0\.0\.1:\d+$/)
const report = { passed: [], requests: [], errors: [] }
const contexts = []
const pass = name => { report.passed.push(name); console.log('PASS', name) }
const endpoint = '/api/dispatch/link-check'
const panel = p => p.locator('.ant-tabs-tabpane-active')
const tab = (p, name = '链接核对') => p.getByRole('tab', { name, exact: true })
const rows = p => panel(p).locator('tbody tr.ant-table-row')
const shot = (p, name) => p.screenshot({ path: output(name + '.png'), animations: 'disabled' })
const search = p => panel(p).getByPlaceholder('搜索品牌名称')
const dropdown = p => p.locator('.ant-select-dropdown:visible')
const control = (p, label) => panel(p).locator('.ant-select').filter({ has: p.getByLabel(label) })
const api = (p, path, fileId) => p.evaluate(async ({path, fileId}) => {
  const r = await fetch(path, {
    headers: { Authorization: 'Bearer ' + localStorage.getItem('token'), 'Content-Type': 'application/json' },
    method: fileId ? 'POST' : 'GET', body: fileId ? JSON.stringify({file_id: fileId}) : undefined,
  })
  return { status: r.status, data: await r.json() }
}, {path, fileId})

async function login(browser, name) {
  const c = await browser.newContext({ viewport: { width: 1590, height: 985 } })
  const p = await c.newPage()
  p.setDefaultTimeout(18000)
  p.on('pageerror', e => report.errors.push(e.message))
  p.on('response', r => { if (r.status() >= 500) report.errors.push(r.url()) })
  await p.goto(url + '/login')
  await p.getByPlaceholder('用户名').fill('coverage_' + name)
  await p.getByPlaceholder('密码').fill('LocalAudit123!')
  await p.getByRole('button', { name: /登\s*录/ }).click()
  await p.waitForURL(u => u.pathname !== '/login')
  await c.tracing.start({ screenshots: true, snapshots: true })
  contexts.push({c, name, p})
  if (name !== 'denied') await p.goto(url + '/dispatch')
  return p
}

async function select(p, label, text) {
  await control(p, label).locator('.ant-select-selector').click()
  await dropdown(p).getByText(text, { exact: true }).click()
}
async function query(p, action, total, qty) {
  const [r] = await Promise.all([p.waitForResponse(r => r.url().includes(endpoint + '?')), action()])
  assert.equal(r.status(), 200)
  const data = await r.json()
  report.requests.push({url: r.url(), total: data.total, sales: data.sales_qty})
  assert.equal(data.total, total)
  assert.equal(data.sales_qty, qty)
  await panel(p).getByText('商品数', { exact: false }).filter({hasText: total.toLocaleString()}).first().waitFor()
  await p.waitForFunction(count => document.querySelectorAll('.ant-tabs-tabpane-active tr.ant-table-row').length === count, data.rows.length)
  assert.match(await panel(p).innerText(), new RegExp('本月销量\\s*' + qty.toLocaleString()))
  return data
}

async function main() {
  const browser = await chromium.launch({ executablePath: '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' })
  let p
  try {
    p = await login(browser, 'admin')
    const choose = (label, text) => () => select(p, label, text)
    const brand = value => async () => { await search(p).fill(value); await search(p).press('Enter') }
    const open = () => tab(p).click()
    const refresh = () => panel(p).getByRole('button', {name: /刷\s*新/}).click()
    const reset = () => panel(p).getByRole('button', {name: /重\s*置/}).click()
    const advanced = () => panel(p).getByRole('button', {name: /高级筛选/}).click()
    const pop = p.locator('.ant-popover:visible')
    const apply = () => pop.getByRole('button', {name: /应\s*用/}).click()
    const initial = await query(p, open, 30, 1880)
    assert.deepEqual(initial.months, [202601, 202512, 202511, 202510])
    assert.equal(initial.rows[0].sales[0], 999)
    const href = rows(p).first().locator('a')
    assert.equal(await href.getAttribute('target'), '_blank')
    assert.equal(await href.getAttribute('href'), 'https://shop.example/direct-speaker')
    await shot(p, 'default')
    await query(p, () => panel(p).locator('.ant-pagination-item-2').click(), 30, 1880)
    assert.equal(await rows(p).count(), 10)
    await query(p, () => select(p, '链接品类', '耳机'), 29, 881)
    assert.equal(await rows(p).count(), 20)
    await query(p, choose('链接月份', '2025-12'), 6, 45)
    const jd = await query(p, choose('链接平台', '京东'), 3, 15)
    assert.deepEqual(jd.months, [202512, 202511, 202510, 202509])
    const january = await query(p, choose('链接月份', '2026-01'), 4, 40)
    assert.deepEqual(january.rows[0].sales, [10, 5, 5, 5])
    assert.match(await rows(p).first().innerText(), /\+100.00%/)
    assert.match(await rows(p).nth(2).innerText(), /上月为 0/)
    assert.match(await rows(p).last().innerText(), /无上月数据/)
    assert.equal(await rows(p).last().locator('a').count(), 0)
    await dropdown(p).waitFor({state: 'hidden'})
    await shot(p, 'comparison')
    pass('L1/L2 跨年、月周隔离、跳转及非 HTTP 文本、品牌变化与零基数')
    await query(p, brand(' alpha '), 2, 20)
    await query(p, brand('不存在'), 0, 0)
    await panel(p).getByText('没有符合筛选条件的商品链接').waitFor()
    await query(p, brand(''), 4, 40)
    for (const [sort, first] of [['品牌名称降序', 'Beta'], ['品牌名称升序', 'Alpha'],
      ['销量环比从低到高', '0.00%'], ['销量环比从高到低', '+100.00%']]) {
      await query(p, choose('链接排序', sort), 4, 40)
      assert((await rows(p).first().innerText()).includes(first))
    }
    await advanced()
    await pop.getByLabel('销量下限').fill('11')
    await pop.getByLabel('销量上限').fill('10')
    await pop.getByText('本月销量下限不能大于上限').waitFor()
    assert(await pop.getByRole('button', {name: /应\s*用/}).isDisabled())
    await pop.getByLabel('销量下限').fill('10')
    await pop.getByLabel('环比下限').fill('100')
    await pop.getByLabel('环比上限').fill('100')
    await shot(p, 'advanced')
    await query(p, apply, 1, 10)
    await advanced()
    await query(p, () => pop.getByRole('button', {name: /清\s*空/}).click(), 4, 40)
    await query(p, reset, 30, 1880)
    await query(p, brand('星海'), 21, 441)
    await query(p, choose('链接排序', '本月销量从低到高'), 21, 441)
    assert.match(await rows(p).first().innerText(), /无线耳机 11/)
    await query(p, choose('链接排序', '本月销量从高到低'), 21, 441)
    assert.match(await rows(p).first().innerText(), /无线耳机 31/)
    await query(p, async () => {
      await panel(p).locator('.ant-pagination-options .ant-select-selector').click()
      await dropdown(p).locator('.ant-select-item-option').filter({hasText: /^50/}).click()
    }, 21, 441)
    assert.equal(await rows(p).count(), 21)
    await p.setViewportSize({width: 1024, height: 875})
    await panel(p).locator('.ant-table-content').evaluate(el => { el.scrollLeft = el.scrollWidth })
    await shot(p, 'narrow')
    await p.setViewportSize({width: 1590, height: 985})
    await query(p, reset, 30, 1880)
    pass('L3–L6 品牌、品类、平台、空态、六种排序、翻页、页长、窄屏、倒置及闭区间')
    const limited = await login(browser, 'limited')
    await query(limited, () => tab(limited).click(), 29, 881)
    assert.equal(await tab(limited, '分发结果下载').count(), 0)
    const empty = await login(browser, 'empty')
    await tab(empty).click()
    await panel(empty).getByText('暂无已分发的月度商品链接').waitFor()
    assert.deepEqual((await api(empty, endpoint + '/options')).data, {months: [], platforms: []})
    await shot(empty, 'no-links')
    await control(limited, '链接品类').locator('.ant-select-selector').click()
    await dropdown(limited).getByText('耳机', {exact: true}).waitFor()
    assert.equal(await dropdown(limited).getByText('音箱', {exact: true}).count(), 0)
    await shot(limited, 'permission')
    assert.equal((await api(limited, endpoint + '?month=202601&category_code=speaker')).status, 403)
    assert.equal((await api(limited, endpoint + '?month=202613')).status, 400)
    assert.equal((await api(limited, endpoint + '?month=202601&change_min=0&change_max=-1')).status, 422)
    const denied = await login(browser, 'denied')
    for (const path of [endpoint + '?month=202601', endpoint + '/options']) {
      assert.equal((await api(denied, path)).status, 403)
      assert.equal((await p.request.get(url + path)).status(), 401)
    }
    pass('L7 授权品类、越权、无目录、匿名、非法条件')
    let release, started, finish
    const pending = new Promise(resolve => { started = resolve })
    const returned = new Promise(resolve => { finish = resolve })
    const pattern = '**/api/dispatch/link-check?**'
    await p.route(pattern, async route => {
      if (route.request().url().includes('platform=jd')) {
        const response = await route.fetch()
        started()
        await new Promise(resolve => { release = resolve })
        await route.fulfill({response})
        finish()
      } else await route.continue()
    })
    await select(p, '链接平台', '京东')
    await pending
    await query(p, choose('链接平台', '天猫'), 4, 400)
    release()
    await returned
    await p.unroute(pattern)
    await p.waitForTimeout(250)
    assert.match(await rows(p).first().innerText(), /天猫/)
    await p.route(pattern, route => route.abort('failed'))
    await refresh()
    await panel(p).getByText('链接核对加载失败，请刷新重试').waitFor()
    assert.equal(await rows(p).count(), 0)
    await shot(p, 'network-error')
    await p.unroute(pattern)
    await query(p, refresh, 4, 400)
    await query(p, reset, 30, 1880)
    await tab(p, '分发管理').click()
    let comparisons = 0
    p.on('request', r => { if (r.url().includes(endpoint + '?')) comparisons++ })
    for (let i = 0; i < 2; i++) {
      const dispatch = await api(p, '/api/dispatch/run', ids.pending_file)
      assert.equal(dispatch.status, 200)
      assert.equal(dispatch.data.status, 'done')
      await query(p, i ? refresh : open, 31, 1887)
      assert.equal(comparisons, i + 1)
    }
    await query(p, brand('新增'), 1, 7)
    pass('L8 旧响应、网络失败隐藏旧表与重试、切回更新和重复分发不累加')
    await p.goto(url + '/manual')
    await p.getByRole('textbox', {name: '搜索使用手册'}).fill('链接核对 销量环比')
    await p.getByText('链接核对：逐个商品检查四个月销量', {exact: true}).scrollIntoViewIfNeeded()
    await p.getByText(/输入品牌名称后按回车/).waitFor()
    await shot(p, 'manual')
    const [download] = await Promise.all([p.waitForEvent('download'), p.getByRole('button', {name: /下载完整手册/}).click()])
    await download.saveAs(output('manual.md'))
    assert(fs.readFileSync(output('manual.md')).equals(fs.readFileSync(output('../使用手册.md'))))
    pass('L9 链接核对手册、搜索、下载逐字一致')
    assert.deepEqual(report.errors, [])
  } catch (e) {
    report.failure = e.stack
    if (p) await shot(p, 'failure').catch(() => {})
    throw e
  } finally {
    fs.writeFileSync(output('results.json'), JSON.stringify(report, null, 2))
    for (const {c, name} of contexts) await c.tracing.stop({ path: output('trace-' + name + '.zip') })
    await browser.close()
  }
}
main().catch(e => { console.error(e); process.exitCode = 1 })
