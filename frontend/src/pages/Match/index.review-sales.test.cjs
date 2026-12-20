const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const mod = {}
const read = file => fs.readFileSync(path.join(__dirname, file), 'utf8')
new Function('exports', ts.transpileModule(read('utils/reviewSales.ts'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText)(mod)

const page = Array.from({length: 20}, (_, i) => ({ id: i + 1, sales_qty: 100 - i }))
const ids = new Set(page.map(r => r.id))
const first = mod.selectedSales(ids, [...page, page[0]], new Map())
assert.equal(first.total, 1810)
ids.add(21)
const second = mod.selectedSales(ids, [{id: 21, sales_qty: 80}], first.quantities)
assert.equal(second.total, 1890)
ids.delete(1)
const fewer = mod.selectedSales(ids, page, second.quantities)
assert.equal(fewer.total, 1790)
assert.equal(fewer.quantities.has(1), false)
assert.equal(mod.selectedSales(new Set(), page, fewer.quantities).quantities.size, 0)
assert.equal(mod.selectedSales(ids, page, new Map()).total, undefined)
assert.equal(mod.selectedSales(new Set([1,2,3]), [
  {id:1,sales_qty:null},{id:2,sales_qty:0},{id:3,sales_qty:-2},
], first.quantities).total, -2)
const manual = JSON.parse(read('../Manual/content.json')).sections.find(s => s.id === 'review')
for (const term of ['筛选总销量','已选销量','20条','跨页','原始销量','勾选','干扰项过滤']) {
  assert.ok(manual.blocks.some(b => b.text?.includes('已选销量') && b.text.includes(term)), term)
}
console.log('Review sales: 20 rows, cross-page changes, missing values, clear and manual passed')
const view = read('index.tsx')
assert.match(view, /filteredLoading \|\| filteredError : pendingLoading \|\| pendingError/)
assert.match(view, /filteredData\?\.filteredQueryKey === filteredQueryKey \? filteredData : undefined/)
