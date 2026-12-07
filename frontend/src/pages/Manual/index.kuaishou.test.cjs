const assert = require('node:assert/strict')
const fs = require('node:fs'), path = require('node:path'), { execFileSync } = require('node:child_process')
const { pathToFileURL } = require('node:url')
;(async () => {
  const root = path.resolve(__dirname, '../../../..')
  const content = JSON.parse(fs.readFileSync(path.join(__dirname, 'content.json'), 'utf8'))
  const { searchSections } = await import(pathToFileURL(path.join(__dirname, 'manualTools.mjs')))
  const section = content.sections.find(section => section.id === 'kuaishou')
  assert(section, 'Operators need a dedicated searchable Kuaishou chapter')
  for (const query of ['快手', '飞瓜 月榜', '量价冲突', '区间价格', '商品价格原文']) {
    assert(searchSections(content.sections, query).some(s => s.id === 'kuaishou'), `Cannot find guide using ${query}`)
  }
  for (const title of ['一、操作前准备', '三、批量上传并核对入库', '四、按文件名品类分发', '五、创建清洗任务并复核', '七、发布、查询和下载', '八、重复上传和常见问题', '九、完成一批数据后的核对清单']) {
    assert(section.blocks.some(block => block.text === title), `Missing operator procedure: ${title}`)
  }
  const mapping = section.blocks.find(block => block.type === 'table' && block.headers[0] === '平台信息')
  assert(mapping.rows.some(row => row[0] === '价格' && row[1] === '商品价格'))
  assert(mapping.rows.some(row => row[0] === '销量' && row[1] === '预估直播销量'))
  assert(mapping.rows.some(row => row[0] === '销额' && row[1] === '预估直播销售额'))
  const text = JSON.stringify(section)
  assert(content.sections.find(s => s.id === 'dispatch').blocks.some(block => block.title === '快手按文件名品类分发'), 'Shared dispatch instructions must identify the filename-routing exception')
  for (const phrase of ['批量确认入库', '执行分发', '进入处理', '发布到分析库', '首推时间', '不取最低价', '该文件不会部分写入', '已支持飞瓜快手月榜导入', '99与99.00']) assert(text.includes(phrase), `Missing guidance: ${phrase}`)
  execFileSync(process.execPath, [path.join(root, 'frontend/scripts/sync-manual.mjs'), '--check'])
  execFileSync(process.execPath, [path.join(root, 'frontend/scripts/sync-kuaishou-guide.mjs'), '--check'])
  console.log('快手指南：完整步骤、真实字段、区间价格限制、异常处理和两份文档同步通过')
})().catch(error => { console.error(error); process.exitCode = 1 })
