const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const compile = source => ts.transpileModule(source, { compilerOptions: { target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS } }).outputText
const mod = { exports: {} }
new Function('exports', compile(fs.readFileSync(path.join(__dirname, 'utils/recentModel.ts'), 'utf8')))(mod.exports)
const memory = mod.exports.createRecentModelSelection()
const options = [{ value: 1, label: '[甲] 系列A K1' }, { value: 2, label: '[乙] K2 · 属性待补' }, { value: 3, label: '[甲] 系列A K1' }]
const shown = (keyword = '', values = options) => memory.displayOptions(values, keyword)
memory.enter('task1:camera')
assert.equal(shown(), options, '首次展开显示全部，不凭空推荐')
const first = memory.beginSelection(1)
assert.equal(shown(), options, '提交未成功前不记忆')
first()
assert.deepEqual(shown(), [options[0]], '空输入只在下拉推荐上次成功型号')
assert.deepEqual(shown('   '), [options[0]], '纯空格恢复推荐')
assert.equal(shown('乙'), options, '输入新词时恢复全部搜索范围，不被推荐限制')
assert.equal(shown('不存在'), options, '是否命中仍交由原有搜索过滤判断')
memory.enter('task1:camera')
assert.deepEqual(shown(), [options[0]], '同任务翻页/筛选保留推荐')
memory.beginSelection(2)
assert.deepEqual(shown(), [options[0]], '失败不覆盖成功型号')
const old = memory.beginSelection(1), recent = memory.beginSelection(2)
recent(); old()
assert.deepEqual(shown(), [options[1]], '过时成功响应不覆盖新选择')
assert.equal(shown('', [options[0]]).length, 1, '不可见的记忆回退全部可选型号')
assert.deepEqual(shown('', [{ value: 2, label: '[乙] 改名 K2' }]), [{ value: 2, label: '[乙] 改名 K2' }], '推荐采用最新标签')
memory.beginSelection(3)()
assert.equal(shown()[0].value, 3, '同名型号必须按ID推荐，不误用同文案型号')
const stale = memory.beginSelection(1)
memory.enter('task2:camera'); stale()
assert.equal(shown(), options, '同品类跨任务隔离迟到响应')
memory.beginSelection(1)(); memory.enter('task2:tablet')
assert.equal(shown(), options, '切品类清空')
memory.enter('task1:camera')
assert.equal(shown(), options, '返回旧任务不恢复旧记忆')
assert.equal(mod.exports.createRecentModelSelection().displayOptions(options, ''), options, '不同页面实例/刷新不共享')
assert.deepEqual(shown('', []), [], '空型号目录安全回退空列表')

// 执行页面实际搜索处理函数，验证异步加载不会覆盖用户输入或已关闭/切换的下拉。
const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8')
const ast = ts.createSourceFile('index.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
const handlers = {}
function visit(node) {
  if (ts.isVariableDeclaration(node) && ['handleModelSearch', 'handleSelectOtherModel', 'handleSelectCandidate', 'handleCreatedModel'].includes(node.name.getText(ast))) handlers[node.name.getText(ast)] = node.initializer.getText(ast)
  ts.forEachChild(node, visit)
}
visit(ast)
async function main() {
  let release, search = '', loading, modelOptions
  const seq = { current: 0 }
  const context = {
    modelSearchSeqRef: seq,
    setModelSearchValue: v => { search = v }, setModelSearchLoading: v => { loading = v },
    reviewDetail: { category_code: 'camera' }, modelOptionsLoader: { load: () => new Promise(resolve => { release = resolve }) },
    setModelOptions: v => { modelOptions = v }, modelOptionFromModel: v => v,
    buildModelSelectOptions: v => v, recentModelSelection: memory,
  }
  const vm = require('node:vm'); vm.createContext(context)
  vm.runInContext(compile('const run = ' + handlers.handleModelSearch) + '\nthis.run = run', context)
  memory.beginSelection(1)()
  let running = context.run(); release(options); await running
  assert.equal(search, '', '响应只加载候选，红框搜索文字保持空白'); assert.equal(loading, false)
  assert.deepEqual(memory.displayOptions(modelOptions, search), [options[0]])
  running = context.run(); search = '新品牌'; release(options); await running
  assert.equal(search, '新品牌', '加载过程中输入的新词不能被记忆回填覆盖')
  running = context.run(); seq.current++; modelOptions = []; search = ''; release(options); await running
  assert.equal(search, ''); assert.deepEqual(modelOptions, [], '关闭或切换商品后不采纳旧响应')
  for (const name of ['handleSelectOtherModel', 'handleSelectCandidate']) {
    const events = []; let shouldFail = false
    const c = { recentModelSelection: { beginSelection: id => { events.push(['begin', id]); return () => events.push(['remember', id]) } },
      setConfirmingIds: update => update(new Set()),
      setSelectedModels: () => {}, confirmMatch: async (id, payload) => { events.push(['save', id, payload.model_id]); if (shouldFail) throw Error('422'); return { data: { match_status: 'confirmed' } } },
      message: { success: () => {} }, modelSelectionFeedback: v => v, refreshReviewWorkbench: async () => {}, fetchSummary: () => {} }
    vm.createContext(c); vm.runInContext(compile('const run = ' + handlers[name]) + '\nthis.run = run', c)
    await c.run(10, 2)
    assert.deepEqual(events, [['begin', 2], ['save', 10, 2], ['remember', 2]])
    events.length = 0; shouldFail = true; await c.run(10, 1)
    assert.deepEqual(events, [['begin', 1], ['save', 10, 1]], name + '失败不能记忆')
  }
  {
    let memo, select
    function find(n) {
      if (ts.isVariableDeclaration(n) && n.name.getText(ast) === 'modelSelectOptions') memo = n.initializer.getText(ast)
      if (ts.isJsxSelfClosingElement(n) && n.tagName.getText(ast) === 'Select' && n.attributes.properties.some(p => p.name?.getText(ast) === 'placeholder' && p.initializer?.text === '搜索/选择其他型号确认')) select = n
      ts.forEachChild(n, find)
    }
    find(ast)
    assert.ok(memo && select)
    const c = { useMemo: fn => fn(), recentModelSelection: memory, allModelSelectOptions: options, modelSearchValue: '' }
    vm.createContext(c)
    assert.deepEqual(vm.runInContext(compile('this.options = ' + memo), c), [options[0]], '页面真实memo只推荐上次ID')
    c.modelSearchValue = '乙'
    assert.equal(vm.runInContext(compile('this.options = ' + memo), c), options, '真实memo切换到全部型号供搜索')
    const value = select.attributes.properties.find(p => p.name?.getText(ast) === 'value').initializer.expression.getText(ast)
    assert.equal(value, 'selectedModels[reviewDetail.id]', '红框选中值只来自本条商品，不取上次记忆')
    assert.equal(select.attributes.properties.find(p => p.name?.getText(ast) === 'searchValue').initializer.expression.getText(ast), 'modelSearchValue')
  }
  // 新建弹窗直接选用也必须在保存成功后更新记忆，仅选中不更新。
  {
    const events = []; let dialog, shouldFail = false
    const c = { modelOptionsLoader: { invalidate: () => {} }, modelSearchSeqRef: { current: 0 },
      setModelSearchLoading: () => {}, modelOptionFromModel: v => v, createModelContext: 'review', reviewDetail: { id: 11 },
      setModelOptions: update => update([]), setCreateModelOpen: () => {}, formatModelLabel: () => '[甲] 新型号',
      Modal: { confirm: config => { dialog = config } },
      recentModelSelection: { beginSelection: id => { events.push(['begin', id]); return () => events.push(['remember', id]) } },
      confirmMatch: async (id, payload) => { events.push(['save', id, payload.model_id]); if (shouldFail) throw Error('422'); return { data: { match_status: 'model_pending' } } },
      message: { success: () => {} }, modelSelectionFeedback: v => v,
      refreshReviewWorkbench: id => events.push(['refresh', id]), setSelectedModels: update => update({}) }
    vm.createContext(c); vm.runInContext(compile('const run = ' + handlers.handleCreatedModel) + '\nthis.run = run', c)
    c.run({ id: 2, attributes_complete: false }); await dialog.onOk()
    assert.deepEqual(events, [['begin', 2], ['save', 11, 2], ['remember', 2], ['refresh', 11]])
    events.length = 0; shouldFail = true; await dialog.onOk()
    assert.deepEqual(events, [['begin', 2], ['save', 11, 2]], '新建后直接选用失败不更新记忆')
    events.length = 0; dialog.onCancel(); assert.deepEqual(events, [], '新建后仅选中不更新成功记忆')
  }
  console.log('Dropdown-only recent model memory: success/failure, scope, stale responses, current labels, user search and real save handlers passed')
}
main().catch(e => { console.error(e); process.exitCode = 1 })
