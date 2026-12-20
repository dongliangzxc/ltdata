const assert = require('node:assert/strict')
const content = require('./content.json')
;(async () => {
  const { searchSections } = await import('./manualTools.mjs')
  const sections = searchSections(content.sections, '只显示当前品类的品牌名称')
  for (const id of ['models', 'model-review']) assert(sections.some(section => section.id === id))
  const note = content.sections.find(s => s.id === 'models').blocks.find(b => b.title === '新建型号时为什么搜不到品牌？')
  for (const phrase of ['先选品类', '清空搜索词', '重选品牌', '已有型号', '品牌管理', '保存型号后']) {
    assert(note.text.includes(phrase), phrase)
  }
})().catch(error => { console.error(error); process.exitCode = 1 })
