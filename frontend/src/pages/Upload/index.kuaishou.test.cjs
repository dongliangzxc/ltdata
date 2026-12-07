const assert = require('node:assert/strict')
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm')
const ts = require('typescript')
const priceFile = path.resolve(__dirname, '../../utils/productPrice.ts')
const moduleObj = { exports: {} }
vm.runInNewContext(ts.transpileModule(fs.readFileSync(priceFile, 'utf8'), { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText,
  { exports: moduleObj.exports, module: moduleObj })
const { productPriceText } = moduleObj.exports
assert.equal(productPriceText('99.00'), '99.00')
assert.equal(productPriceText(null), null)
assert.equal(productPriceText('168.00 - 175.00'), '168.00 - 175.00（区间价，不参与单价计算）')
assert.equal(productPriceText('0～0'), '0～0（区间价，不参与单价计算）')
console.log('快手价格展示：单价、区间价、零区间及空值通过')
