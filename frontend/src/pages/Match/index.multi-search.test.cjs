const fs = require('node:fs'), assert = require('node:assert/strict'), path = require('node:path'), ts = require('typescript')
const read = file => fs.readFileSync(path.join(__dirname, file), 'utf8')
const helpers = {}
new Function('exports', ts.transpileModule(read('../../utils/productSearch.ts'), { compilerOptions: {
  module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020,
}}).outputText)(helpers)
const { fieldLabels, changeField, productParams, searchFields, sharedFields, pickFields } = helpers
assert.equal(fieldLabels.item_id, '商品ID')
assert.deepEqual(sharedFields, ['item_name','item_id','brand_raw'])
const id = '0012345678901234567890123456'
const a = changeField({}, 'item_id', '  '+id+' ', 'review')
assert.deepEqual(productParams(a, searchFields.review), {search_by:'item_id',keyword:id})
const b = changeField(a, 'brand_raw', '华为，Sony', 'review')
const c = changeField(b, 'series', '测试', 'review')
assert.deepEqual(JSON.parse(productParams(c,searchFields.review).search_filters), c)
assert.deepEqual(JSON.parse(productParams(c,sharedFields).search_filters), b)
assert.deepEqual(changeField(b,'brand_raw',' ，；、\t','review'),a)
assert.deepEqual(changeField(a,'item_id','','review'),{})
assert.deepEqual(changeField(a,'item_id','2','review'),{item_id:'2'})
assert.deepEqual(pickFields(c,sharedFields),b)
assert.deepEqual(productParams({reason_keyword:'x'}, sharedFields),{})
assert.deepEqual(changeField({},'brand_raw','  A B  ','brand'),{brand_raw:'A B'})
const ui=read('../../components/ProductSearch.tsx')
assert.ok(ui.includes("text.replace(/\\s+/g, ' ')"))
assert.ok(ui.includes('if (draft !== undefined) submit(draft)'))
assert.equal((read('index.tsx').match(/\.\.\.queueFilters,/g)||[]).length,6)
const notes = JSON.parse(read('../Manual/content.json')).sections.find(s=>s.id==='review').blocks
const text = notes.filter(n=>['商品ID与多个条件搜索','多字段筛选与批量处理'].includes(n.title)).map(n=>n.text).join('')
for (const word of ['不同字段同时满足','清空搜索','商品ID','包含任一条件','前导零','长数字','跨页','批量','干扰项','权限','分隔符','状态统计','普通字符']) assert.ok(text.includes(word),word)
console.log('Field intersections, edit, remove, reset, shared scope, paste and batch/manual passed')
