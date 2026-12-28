const assert = require('node:assert/strict')
const content = require('./content.json')
const text = JSON.stringify(content)
for (const phrase of ['最新的可用月份', '2099-02', '2026-13', '多选月份', '清空月份后恢复最新可用月份', '暂无可核对的月份']) {
  assert(text.includes(phrase), `手册缺少核对月份说明：${phrase}`)
}
for (const phrase of ['月度汇总与逐规则前3月对比', '原始销量', '前1月条数', '环比绝对值达到30%', '无对应源数据', '只看零命中']) {
  assert(text.includes(phrase), `手册缺少规则核对口径：${phrase}`)
}
console.log('Dispatch coverage manual: passed')
