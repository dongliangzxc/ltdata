const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')

// Execute the actual JSX callback: selection saves once; clearing only clears
// this row's draft and never sends a confirmation with an empty model ID.
const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8')
const ast = ts.createSourceFile('index.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
let select
function visit(node) {
  if (ts.isJsxSelfClosingElement(node) && node.tagName.getText(ast) === 'Select'
    && node.attributes.properties.some(p => p.name?.getText(ast) === 'placeholder'
      && p.initializer?.text === '搜索/选择其他型号确认')) select = node
  ts.forEachChild(node, visit)
}
visit(ast)
assert.ok(select, 'current model selector exists')
const callback = select.attributes.properties.find(p => p.name?.getText(ast) === 'onChange').initializer.expression
const js = ts.transpileModule('const change = ' + callback.getText(ast), { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText
let selected = { 12: 101, 13: 202 }, calls = []
const context = { reviewDetail: { id: 12 }, setSelectedModels: update => { selected = update(selected) },
  handleSelectOtherModel: (row, model) => { calls.push([row, model]) } }
vm.createContext(context)
vm.runInContext(js + '\nthis.change = change', context)
context.change(303)
assert.deepEqual(calls, [[12, 303]], 'selecting a model must save immediately once')
context.change(undefined)
assert.deepEqual(calls, [[12, 303]], 'clearing must not confirm or erase the saved model')
assert.deepEqual({ ...selected }, { 13: 202 }, 'clearing must preserve other rows')
context.reviewDetail = { id: 13 }
context.change(404)
assert.deepEqual(calls, [[12, 303], [13, 404]], 'switching rows must save to the current row')
const currentModelBlock = source.slice(source.indexOf('<Descriptions.Item label="当前型号">'), source.indexOf('<Descriptions.Item label="国家">', source.indexOf('<Descriptions.Item label="当前型号">')))
assert.doesNotMatch(currentModelBlock, /确认完成|保存型号，稍后补属性/, 'current model must not require a second save button')
assert.match(currentModelBlock, /新建型号/, 'create model entry remains available')
console.log('Current model: immediate save, clear boundary, row isolation and removed button passed')
