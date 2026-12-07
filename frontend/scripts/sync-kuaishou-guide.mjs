import { readFileSync, writeFileSync } from 'node:fs'
import { renderManualMarkdown } from '../src/pages/Manual/manualTools.mjs'

const content = JSON.parse(readFileSync(new URL('../src/pages/Manual/content.json', import.meta.url), 'utf8'))
const section = content.sections.find(section => section.id === 'kuaishou')
if (!section) throw new Error('缺少快手数据操作指南章节')
const markdown = renderManualMarkdown({
  ...content, title: '快手数据操作指南', audience: '负责快手数据上传、复核及交付的运营人员',
  intro: section.summary, sections: [section],
})
const output = new URL('../../docs/快手数据操作指南.md', import.meta.url)
if (process.argv.includes('--check')) {
  if (readFileSync(output, 'utf8') !== markdown) throw new Error('快手指南与站内手册不一致，请运行 sync-kuaishou-guide.mjs')
  console.log('快手独立指南与站内手册章节一致')
} else {
  writeFileSync(output, markdown)
  console.log('已生成快手数据操作指南')
}
