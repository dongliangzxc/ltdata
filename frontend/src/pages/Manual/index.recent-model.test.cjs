const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')

;(async () => {
  const content = JSON.parse(fs.readFileSync(path.join(__dirname, 'content.json'), 'utf8'))
  const { searchSections, renderManualMarkdown } = await import(pathToFileURL(path.join(__dirname, 'manualTools.mjs')))
  const review = content.sections.find(section => section.id === 'review')
  const note = review.blocks.find(block => block.title === '连续补同品牌同型号商品')
  for (const text of ['原品牌', '入库品牌', '输入框保持空白', '仅下方候选列表推荐', '点击该选项才会保存', '清空搜索词后重新显示', '搜索范围仍为当前品类全部型号', '候选', '新建型号', '失败', '翻页', '切换任务', '刷新页面', '已删除', '权限']) {
    assert(note.text.includes(text), `Missing workflow boundary: ${text}`)
  }
  for (const query of ['连续补同品牌同型号商品', '上次成功选用']) {
    assert(searchSections(content.sections, query).some(section => section.id === 'review'))
  }
  assert.equal(renderManualMarkdown(content), fs.readFileSync(path.resolve(__dirname, '../../../../docs/使用手册.md'), 'utf8'))
  console.log('Recent model manual: brand search, save boundary, failure, scope and download consistency passed')
})().catch(error => { console.error(error); process.exitCode = 1 })
