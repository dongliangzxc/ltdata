const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
;(async () => {
  const content = JSON.parse(fs.readFileSync(path.join(__dirname, 'content.json')))
  const { searchSections, renderManualMarkdown } = await import('./manualTools.mjs')
  assert(searchSections(content.sections, '分发结果下载品类').some(s => s.id === 'dispatch'))
  for (const id of ['dispatch', 'access']) {
    const text = JSON.stringify(content.sections.find(s => s.id === id))
    for (const phrase of ['留空始终表示未授权', '取交集', '已有下载链接立即受限', '匿名访问返回401', '管理员默认允许全部品类']) assert(text.includes(phrase), phrase)
  }
  assert.equal(renderManualMarkdown(content), fs.readFileSync(path.join(__dirname, '../../../../docs/使用手册.md'), 'utf8'))
})().catch(e => { console.error(e); process.exitCode = 1 })
