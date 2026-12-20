const assert = require('node:assert/strict')
const content = require('./content.json')
;(async () => {
  const { searchSections, renderManualMarkdown } = await import('./manualTools.mjs')
  const found = searchSections(content.sections, '中间分割线')
  for (const id of ['models','model-review']) {
    const section = found.find(s => s.id === id)
    assert(section, id)
    for(const term of ['弹窗宽度','分割线','恢复默认']) assert(JSON.stringify(section).includes(term))
  }
  const full = renderManualMarkdown(content)
  for (const term of ['拖动弹窗左边缘或右边缘','总宽度保持不变','方向键微调','无图或窄屏','不会保存型号或改变商品状态']) assert(full.includes(term),term)
})().catch(error => { console.error(error); process.exitCode = 1 })
