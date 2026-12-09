const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const exportsObject = {}
const source = fs.readFileSync(path.join(__dirname, 'templateMapping.ts'), 'utf8')
vm.runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText, { exports: exportsObject })
const resolve = exportsObject.templateMapping
for (const platform of ['amazon', 'shopee']) {
  const map = { '价格': 'price', '月销售额': 'sales_amount', ASIN: 'item_id' }
  const result = resolve(['价格(₫)', '月销售额（USD）', 'ASIN', '排名'], map, platform)
  assert.equal(result['价格(₫)'], 'price')
  assert.equal(result['月销售额（USD）'], 'sales_amount')
  assert.equal(result.ASIN, 'item_id')
  assert.equal(result['排名'], '__ext__')
  const duplicate = resolve(['价格', '价格(₫)'], map, platform)
  assert.equal(duplicate['价格'], '__ext__')
  assert.equal(duplicate['价格(₫)'], '__ext__')
  assert.equal(resolve(['价格（USD）'], { '价格': 'price', '价格(₫)': 'ref_price' }, platform)['价格（USD）'], '__ext__')
  assert.equal(resolve(['价格（USD）'], { '价格(₫)': 'price' }, platform)['价格（USD）'], 'price')
}
const map = { '价格': 'price' }
for (const platform of ['jd', 'tmall', 'taobao', 'kuaishou', undefined]) assert.equal(resolve(['价格(₫)'], map, platform), map)
console.log('Overseas template mapping: currency labels, saved variants, conflicts, extras and existing platforms passed')
