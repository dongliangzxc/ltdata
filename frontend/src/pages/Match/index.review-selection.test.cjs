const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const read = file => fs.readFileSync(path.join(__dirname, file), 'utf8')
const ast = ts.createSourceFile('index.tsx', read('index.tsx'), ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
const definitions = []
function visit(node) {
  if (ts.isVariableDeclaration(node) &&
      ['selectionOnly','showBatchSelection','showCheckbox','toggleBatchIds','resetBatchSelection'].includes(node.name.getText(ast))) {
    definitions.push('const ' + node.getText(ast))
  }
  ts.forEachChild(node, visit)
}
visit(ast)
const setup = new Function('activeTab','setBatchAllPages','setSelectedBatchIds','setBatchConfirmIds',
  ts.transpileModule(definitions.join('\n'), {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText +
  'return {selectionOnly, showBatchSelection, showCheckbox, toggleBatchIds, resetBatchSelection}')

for (const tab of ['matched','confirmed','excluded','text_only','pending','ignored','unidentified_brand',
                   'disputed','filtered','ai_confirmed','model_pending','attrs_pending','invalid_model']) {
  let ids = new Set(), all = false, confirm = [1]
  const {selectionOnly, showBatchSelection, showCheckbox, toggleBatchIds, resetBatchSelection} =
    setup(tab, v=>all=v, update=>ids=typeof update==='function'?update(ids):update, v=>confirm=v)
  const readOnly = ['matched','confirmed','excluded'].includes(tab)
  const toolbar = readOnly || ['pending','text_only','ignored','unidentified_brand'].includes(tab)
  assert.deepEqual([selectionOnly,showBatchSelection,showCheckbox],[readOnly,toolbar,toolbar || tab==='disputed'],tab)
  if (!showCheckbox) continue
  const first = Array.from({length:20},(_,i)=>i+1)
  toggleBatchIds([3],true)
  const prev = ids
  toggleBatchIds(first,true)
  assert.deepEqual([...prev],[3])
  assert.equal(ids.size,20)
  toggleBatchIds([21,22,21],true)
  toggleBatchIds(first,false)
  assert.deepEqual([...ids],[21,22])
  all = true
  toggleBatchIds([22],false)
  assert.deepEqual([all,...ids],[false,21])
  all = true
  resetBatchSelection()
  assert.deepEqual([all,ids.size,confirm],[false,0,[]])
}
const manual = JSON.parse(read('../Manual/content.json')).sections.find(s=>s.id==='review')
const note = manual.blocks.find(b=>b.title==='已匹配、已人工确认、已排除如何批量选择？')
for (const word of ['全选当前页','选择全部搜索结果','取消跨页选择','清空勾选','已选销量','单条','权限']) {
  assert.ok(note.text.includes(word),word)
}
console.log('Review selection gates, cross-page IDs, clear and manual passed')
