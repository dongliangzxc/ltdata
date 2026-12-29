const assert = require('node:assert/strict')
const content = require('../Manual/content.json')
;(async () => {
  const { changeText, invalidRange, linkHref } = await import('./linkCheck.mjs')
  assert.equal(changeText(10, null, null), '无上月数据')
  assert.equal(changeText(0, 0, null), '持平')
  assert.equal(changeText(12, 0, null), '上月为 0')
  assert.equal(changeText(4, 3, 33.33), '+33.33%')
  assert.equal(changeText(2, 2, 0), '0.00%')
  assert.equal(changeText(-1, -2, 50), '+50.00%')
  assert.equal(changeText(0, 9, -100), '-100.00%')
  assert.equal(invalidRange({ sales_min: 0, sales_max: 0, change_min: -30 }), '')
  assert.match(invalidRange({ sales_min: 0, sales_max: -1 }), /销量下限/)
  assert.match(invalidRange({ change_min: 1, change_max: 0 }), /环比下限/)
  for (const url of ['javascript:alert(1)', 'data:text/html,x', 'about:blank', '//example.org', 'https://', '']) {
    assert.equal(linkHref(url), undefined)
  }
  for (const url of ['https://example.org/Buy?q=1', 'http://example.org/x']) assert.equal(linkHref(url), url)
  const { searchSections } = await import('../Manual/manualTools.mjs')
  const doc = searchSections(content.sections, '链接核对 销量环比').find(s => s.id === 'dispatch')
  for (const text of ['高级筛选', '前3月销量', '无上月数据', '最新已完成', '只计一次', '品类权限']) {
    assert(JSON.stringify(doc).includes(text), text)
  }
  console.log('Link check display, ranges, URLs and manual passed')
})().catch(e => { console.error(e); process.exitCode = 1 })
