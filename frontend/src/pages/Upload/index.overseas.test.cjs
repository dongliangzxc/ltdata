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
for (const platform of ['amazon', 'shopee']) {
  const mapping = { '实际价格': 'price', 'Listing月销额': 'sales_amount', ASIN: 'item_id' }
  for (const [price, amount] of [['商品价格 ₫', '月销售额 / VND'], ['USD实际价格', 'Listing月销额 USD'], ['价格【RM】', '月销额【RM】'], ['当地货币价格/件', '商品销售额（印尼盾）']]) {
    const result = resolve([price, amount, 'ASIN', '排名', '销量/VND'], mapping, platform)
    assert.equal(result[price], 'price')
    assert.equal(result[amount], 'sales_amount')
    assert.equal(result.ASIN, 'item_id')
    assert.equal(result['排名'], '__ext__')
    assert.equal(result['销量/VND'], '__ext__')
    assert.deepEqual(JSON.parse(JSON.stringify(resolve(Object.keys(result), result, platform))), JSON.parse(JSON.stringify(result)))
  }
  const result = resolve(['价格', 'USD商品价格', '月销售额', 'Listing月销额/USD'], mapping, platform)
  assert(Object.values(result).every(field => field === '__ext__'))
  assert.equal(resolve(['价格计算后的销额'], mapping, platform)['价格计算后的销额'], 'sales_amount')
  assert.equal(resolve(['商品价格/RM'], { '商品价格/RM': 'ref_price' }, platform)['商品价格/RM'], 'ref_price')
  assert.equal(resolve(['商品价格/RM'], { '商品价格/RM': '__ext__' }, platform)['商品价格/RM'], '__ext__')
}
console.log('Overseas fuzzy keywords: prefixes, units, amount priority, explicit rules, collisions and repeat application passed')
