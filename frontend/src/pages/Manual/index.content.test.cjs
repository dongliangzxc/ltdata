const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const { pathToFileURL } = require('node:url')

;(async () => {
  const content = JSON.parse(fs.readFileSync(path.join(__dirname, 'content.json'), 'utf8'))
  const { searchSections, renderManualMarkdown } = await import(pathToFileURL(path.join(__dirname, 'manualTools.mjs')))
  const ids = new Set(content.sections.map(section => section.id))
  assert.equal(ids.size, content.sections.length, 'Duplicate chapter anchors would make navigation ambiguous')
  for (const link of content.quickLinks) assert(ids.has(link.target), `Broken quick link: ${link.target}`)
  for (const section of content.sections) {
    assert.match(section.id, /^[a-z][a-z0-9-]*$/)
    assert(section.title && section.summary && section.group)
    for (const block of section.blocks) {
      assert(['heading', 'paragraph', 'table', 'list', 'steps', 'note'].includes(block.type))
      if (block.type === 'table') {
        assert(block.headers.length > 0)
        for (const row of block.rows) assert.equal(row.length, block.headers.length, `Misaligned table in ${section.id}`)
      }
    }
  }

  assert.equal(searchSections(content.sections, '   '), content.sections)
  assert(searchSections(content.sections, '型号管理').some(section => section.id === 'models'), 'Old menu terminology must still find current instructions')
  assert(searchSections(content.sections, 'ＵＲＬ　去重').some(section => section.id === 'mappings'), 'Search must support width variants and multiple keywords')
  assert(searchSections(content.sections, '规格名称').some(section => section.id === 'metadata'), 'Fields inside tables must be searchable')
  assert(searchSections(content.sections, '409').some(section => section.id === 'faq'), 'Error codes must find troubleshooting')
  for (const query of ['只补机型', '导出批次', '暂存属性', '已有的有效取值']) {
    assert(searchSections(content.sections, query).some(section => section.id === 'model-review'), `Staged review instructions must be discoverable: ${query}`)
  }
  assert.deepEqual(searchSections(content.sections, '不存在的手册关键词xyz'), [])
  const original = JSON.stringify(content)
  searchSections(content.sections, '导入')
  assert.equal(JSON.stringify(content), original, 'Filtering must not remove chapters from the downloadable manual')

  const markdown = renderManualMarkdown(content)
  assert.equal(markdown, fs.readFileSync(path.resolve(__dirname, '../../../../docs/使用手册.md'), 'utf8'), 'Website/download and repository manual must be identical')
  for (const id of ids) assert(markdown.includes(`<a id="${id}"></a>`), `Missing document anchor: ${id}`)
  assert(!/luotu123|密码[：:]\s*`?(?:admin|luotu)/.test(markdown), 'The manual must not distribute a default password')
  const modelReviewText = JSON.stringify(content.sections.find(section => section.id === 'model-review'))
  for (const phrase of ['所有品类', '处理视图', '属性完整时直接人工确认', '对应导出批次', '不包含自动已匹配', '成品管理', '同一任务页']) assert(modelReviewText.includes(phrase), `Missing integrated workflow: ${phrase}`)
  assert(!markdown.includes('回专页'), 'Legacy page wording must not misdirect users')
  for (const query of ['属性联想', '已有取值', '手动填写']) assert(searchSections(content.sections, query).some(s => s.id === 'model-review'), `Missing suggestion search alias: ${query}`)
  const hints = content.sections.find(s => s.id === 'model-review')
  for (const title of ['输入属性时使用已有取值提示', '选值之后仍要保存']) assert(hints.blocks.some(b => b.title === title), `Missing suggestion guidance: ${title}`)
  const fieldTable = hints.blocks.find(b => b.type === 'table' && b.headers[0] === '字段类型')
  assert.equal(fieldTable.rows.length, 3, 'Explain text, numeric and enum controls separately')
  const faqText = JSON.stringify(content.sections.find(s => s.id === 'faq'))
  for (const phrase of ['没有出现联想提示', '选择了已有属性值']) assert(faqText.includes(phrase))
  const review = content.sections.find(section => section.id === 'review')
  const results = content.sections.find(section => section.id === 'results')
  const coefficientNote = results.blocks.find(block => block.title === '销量系数范围与批量导入失败行')
  for (const phrase of ['999.9999', '2147483647', '调整后销售额', '系数为1500']) {
    assert(coefficientNote?.text.includes(phrase), `Missing coefficient/import failure guidance: ${phrase}`)
  }
  const issueNote = results.blocks.find(block => block.title === '批量上传量价时如何定位问题行？')
  for (const phrase of ['商品ID/名称/链接', '失败原因', '部分更新', '前500条', '预览不写库']) {
    assert(issueNote?.text.includes(phrase), phrase)
  }
  assert(searchSections(content.sections, '未更新明细').some(section => section.id === 'results'))
  assert(searchSections(content.sections, '型号选项中的产品系列').some(section => section.id === 'review'), '系列展示规则必须可搜索')
  const seriesNote = review.blocks.find(block => block.title === '型号选项中的产品系列')
  for (const phrase of ['不根据品牌', '无品牌', '一键确认', '型号失效', '型号名称仍可用于搜索', '型号ID']) {
    assert(seriesNote?.text.includes(phrase), `系列展示说明遗漏：${phrase}`)
  }
  const queueTable = review.blocks.find(block => block.type === 'table')
  assert.equal(queueTable.rows.length, 13, 'Review instructions include the model-confirmed and staged queues for enabled categories')
  for (const name of ['机型待核对', '待补属性']) {
    assert(queueTable.rows.some(row => row[0] === name), `Missing staged queue: ${name}`)
  }
  const menu = fs.readFileSync(path.resolve(__dirname, '../../components/Layout/index.tsx'), 'utf8')
  const titles = ['产品字段定义', '产品属性管理', '映射管理', '清洗任务', '数据分发', '匹配结果', '查询工作台', '数据导出']
  for (const title of titles) {
    assert(menu.includes(`label: '${title}'`), `Manual references a renamed menu: ${title}`)
    assert(markdown.includes(title), `Missing current menu: ${title}`)
  }
  const escaped = renderManualMarkdown({ ...content, sections: [{ ...content.sections[0], blocks: [{ type: 'table', headers: ['a', 'b'], rows: [['one|two', 'first\nsecond']] }] }] })
  assert(escaped.includes('one\\|two') && escaped.includes('first<br>second'), 'Downloaded tables must preserve delimiters and newlines')
  console.log('Manual navigation, search, current workflows and document consistency passed')
})().catch(error => { console.error(error); process.exitCode = 1 })
