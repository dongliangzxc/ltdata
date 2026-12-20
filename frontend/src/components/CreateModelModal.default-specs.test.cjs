const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const source = fs.readFileSync(path.join(__dirname, 'CreateModelModal.tsx'), 'utf8')
const ast = ts.createSourceFile('modal.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
let initial, resetEffect, radio, handleOk
function visit(node) {
  if (ts.isVariableDeclaration(node) && node.name.getText(ast) === '[fillSpecsNow, setFillSpecsNow]') initial = node.initializer.arguments[0].getText(ast)
  if (ts.isCallExpression(node) && node.expression.getText(ast) === 'useEffect' && node.arguments[0].getText(ast).includes('setFillSpecsNow')) resetEffect = node.arguments[0]
  if (ts.isJsxSelfClosingElement(node) && node.tagName.getText(ast) === 'Radio.Group') radio = node
  if (ts.isVariableDeclaration(node) && node.name.getText(ast) === 'handleOk') handleOk = node.initializer
  ts.forEachChild(node, visit)
}
visit(ast)
assert.equal(initial, 'true', 'first opening must default to filling attributes')
const attr = name => radio.attributes.properties.find(p => p.name?.getText(ast) === name).initializer.expression.getText(ast)
const calls = []
const context = {
  open: true, saving: false, fillSpecsNow: false, setFillSpecsNow: v => { context.fillSpecsNow = v },
  form: { resetFields() {}, setFieldsValue() {}, validateFields: async () => ({ brand_code: 'B', model_code: ' QA ', spec_values: { required: ' 4K ', optional: ' ' } }) },
  loadBrands() {}, brandSearchSeqRef: { current: 0 },
  cleanJobId: 17, deferSpecs: false, metadataReady: true, metadataSeqRef: { current: 1 },
  metadataSpecs: [{ spec_name: 'required' }, { spec_name: 'optional' }], defaultCategoryCode: 'camera',
  trimOrNull: v => (v ?? '').trim() || null, selectedBrand: { brand_code: 'B', brand_name: '品牌' },
  setSaving() {}, createModel: async (p, job) => { assert.equal(job, 17); calls.push(p); return { data: p } }, onCreated() {},
}
vm.createContext(context)
const compile = js => ts.transpileModule(js, { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText
vm.runInContext(compile('this.reset = ' + resetEffect.getText(ast) + '; this.change = ' + attr('onChange') + '; this.submit = ' + handleOk.getText(ast)), context)
context.reset()
assert.equal(context.fillSpecsNow, true)
context.change({ target: { value: false } })
assert.equal(context.fillSpecsNow, false)
context.open = false; context.reset()
assert.equal(context.fillSpecsNow, false, 'closed render must not reset current state')
context.open = true; context.reset()
assert.equal(context.fillSpecsNow, true, 'cancel/creation followed by reopen restores default')
assert.equal(attr('disabled'), 'saving')
assert.match(source, /const deferSpecs = isCleanTask && !fillSpecsNow/, 'product management cannot defer')
;(async () => {
  await context.submit()
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0].specs)), [{ spec_name: 'required', spec_value: '4K' }])
  context.deferSpecs = true; context.metadataReady = false
  await context.submit()
  assert.deepEqual(JSON.parse(JSON.stringify(calls[1].specs)), [], 'explicit model-only submission excludes specs even if form retained values')
  context.deferSpecs = false
  await context.submit()
  assert.equal(calls.length, 2, 'loading/error blocks default creation')
  context.metadataReady = true
  context.selectedBrand = { brand_code: 'OTHER' }
  await context.submit()
  assert.equal(calls.length, 2, 'a mismatched brand cannot submit')
  context.selectedBrand = { brand_code: 'B', brand_name: '品牌' }
  context.defaultCategoryCode = null
  await context.submit()
  assert.equal(calls.length, 2, 'a missing category cannot submit')
  context.defaultCategoryCode = 'camera'
  context.form.validateFields = async () => { throw new Error('required') }
  await context.submit()
  assert.equal(calls.length, 2, 'invalid required values never submit')
  context.form.validateFields = async () => { context.metadataSeqRef.current++; return {} }
  await context.submit()
  assert.equal(calls.length, 2, 'stale category validation never submits')
  console.log('CreateModelModal default mode, explicit selection, reopen, payload, validation and stale scope passed')
})().catch(e => { console.error(e); process.exitCode = 1 })
