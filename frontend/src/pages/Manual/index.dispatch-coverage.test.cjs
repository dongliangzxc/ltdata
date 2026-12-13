const assert = require('node:assert/strict')
const content = require('./content.json')
const text = JSON.stringify(content)
for (const phrase of ['月度汇总与逐规则前3月对比', '原始销量', '前1月条数', '环比绝对值达到30%', '无对应源数据', '只看零命中']) {
  assert(text.includes(phrase), `手册缺少规则核对口径：${phrase}`)
}
console.log('Dispatch coverage manual: passed')
