const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const read = p => fs.readFileSync(path.resolve(__dirname, p),'utf8')
function load(p) {
  const out = {}
  const code = ts.transpileModule(read(p), { compilerOptions:{ module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText
  new Function('exports', code)(out)
  return out
}
const { initial, assign, validate, formatted } = load('design.ts')
const fields = { brand:'品牌', platform:'平台', 'spec:屏幕':'屏幕' }
const design = initial(), sheet = design.sheets[0]
assert.equal(validate(design, fields), '')
const flipped = assign(sheet,'row','platform')
assert.equal(flipped.column,'brand')
assert.equal(flipped.row,'platform')
assert.equal(sheet.row,'brand')
assert.equal(assign(sheet,'column','spec:屏幕').column,'spec:屏幕')
assert.equal(assign({...sheet,column:''},'column','brand').column,'')
for (const patch of [{name:' '},{name:'含/'},{name:'['},{name:'x'.repeat(32)},{name:'History'},{row:'spec:已删除'},{metrics:[]},{column:'brand'}]) {
  assert(validate({...design, sheets:[{...sheet,...patch}]}, fields))
}
assert(validate({...design,sheets:[sheet,sheet]},fields))
assert.equal(formatted(null,'qty_yoy'),'—')
assert.equal(formatted(0,'amount'),'0.00')
assert.equal(formatted(-.55,'qty_mom'),'-55.00%')
const { canAccessPath } = load('../../auth/permissions.ts')
for (const [permissions, allowed] of [[[],false],[['processing_workbench'],false],[['product_management'],true]]) {
  assert.equal(canAccessPath({permissions},'/monthly-reports'),allowed)
}
assert.equal(canAccessPath({is_admin:1},'/monthly-reports'),true)
assert(read('../../App.tsx').includes('path="/monthly-reports" element={<ProtectedPage>'))
assert(read('../../components/Layout/index.tsx').includes("key: '/monthly-reports'"))
const chapter = require('../Manual/content.json').sections.find(s=>s.id==='monthly-reports')
for (const term of ['修正优先','已发布','占比','环比','同比','个人模板','30 分钟']) assert(JSON.stringify(chapter).includes(term))
console.log('PASS monthly design, field assignment, validation, numeric formatting, access and manual')
