const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const content = require('./content.json')

;(async () => {
  const { searchSections, renderManualMarkdown } = await import('./manualTools.mjs')
  const sections = searchSections(content.sections, '仅剩待补属性时如何导出本月数据')
  assert.equal(sections.length, 1)
  const text = JSON.stringify(sections[0])
  for (const term of ['待补型号属性', '不计入已处理行数', '周度或跨月任务', '成品管理及相应品类权限']) {
    assert(text.includes(term), term)
  }
  const md = renderManualMarkdown(content)
  assert.doesNotMatch(md, /待补属性清空后才可导出|全部处理完成后才能导出/)
  assert.equal(md, fs.readFileSync(path.resolve(__dirname, '../../../../docs/使用手册.md'), 'utf8'))
})().catch(error => { console.error(error); process.exitCode = 1 })
