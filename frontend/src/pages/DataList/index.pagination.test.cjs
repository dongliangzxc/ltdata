const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const ts = require('typescript')

const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8')
const ast = ts.createSourceFile('index.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
let initializer
function walk(node) {
  if (ts.isVariableDeclaration(node) && node.name.getText(ast) === 'handleTableChange') initializer = node.initializer.getText(ast)
  ts.forEachChild(node, walk)
}
walk(ast)
assert.ok(initializer, 'Table change handler must exist')
const javascript = ts.transpileModule(`const handler = ${initializer}`, {
  compilerOptions: { target: ts.ScriptTarget.ES2020 },
}).outputText
let page = 1
let sortBy = 'price'
let sortOrder = 'desc'
const handler = new Function('setPage', 'setSortBy', 'setSortOrder', `${javascript}; return handler`)(
  value => { page = value }, value => { sortBy = value }, value => { sortOrder = value },
)

// Ant Design invokes pagination.onChange first, then Table.onChange.
for (const targetPage of [2, 5]) {
  page = targetPage
  handler({ current: targetPage, pageSize: 20 }, {}, {}, { action: 'paginate' })
  assert.equal(page, targetPage, 'Pagination must retain the requested page')
  assert.equal(sortBy, 'price', 'Pagination must retain the current server sort')
}
handler({}, {}, { field: 'sales_qty', order: 'ascend' }, { action: 'sort' })
assert.equal(page, 1, 'Changing sort should return to page one')
assert.equal(sortBy, 'sales_qty')
assert.equal(sortOrder, 'asc')
page = 3
handler({}, {}, {}, { action: 'sort' })
assert.equal(page, 1, 'Clearing sort should return to page one')
assert.equal(sortBy, undefined)
assert.match(source, /onChange: \(p, ps\) => \{ setPage\(p\); setPageSize\(ps\) \}/)
console.log('DataList pagination retains page and sorting; sort changes reset page')
