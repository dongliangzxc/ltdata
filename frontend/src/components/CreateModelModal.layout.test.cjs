// Render the production component with metadata fixtures; assert visible field order.
const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const ts = require('typescript')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
const source = fs.readFileSync(path.join(__dirname, 'CreateModelModal.tsx'), 'utf8')
const extras = [
  { id: 1, category_code: 'tablet', field_key: 'series', field_label: '产品系列', required: 1 },
  { id: 2, category_code: 'new_category', field_key: 'series', field_label: '产品系列', required: 0 },
]
const container = ({ children }) => React.createElement('div', null, children)
const Form = Object.assign(container, {
  useForm: () => [{}], useWatch: () => undefined,
  Item: ({ label, rules, children }) => React.createElement('section', {
    'data-label': label, 'data-required': rules?.some(rule => rule.required) || undefined,
  }, children),
})
const moduleMock = { exports: {} }
const sandbox = {
  module: moduleMock, exports: moduleMock.exports,
  require(name) {
    if (name === 'react') return { ...React, useState: initial => [initial?.fields ? {
      ...initial, category: 'tablet', fields: [
        { id: 1, spec_name: '屏幕尺寸', required: true },
        { id: 2, spec_name: '屏幕类型', required: false },
      ],
    } : initial, () => {}], useMemo: fn => fn(), useEffect() {}, useRef: value => ({ current: value }) }
    if (name === 'react/jsx-runtime') return require(name)
    if (name === 'antd') return { Form, Typography: { Text: container }, Radio: { Group: container }, ...Object.fromEntries(['Alert', 'Button', 'Col', 'Divider', 'Input', 'InputNumber', 'Modal', 'Row', 'Select', 'Spin'].map(k => [k, container])) }
    if (name === '@ant-design/icons') return { PlusOutlined: container }
    if (name === 'ahooks') return { useRequest: () => ({ data: extras }) }
    if (name === './CreationSpecInput') return { default: ({ category, job, definition }) =>
      React.createElement('input', { 'data-source': [category, job, definition.spec_name].join('/') }), __esModule: true }
    if (name === './CreateModelDialog') return { default: container, __esModule: true }
    if (name.endsWith('/CreateBrandModal') || name.endsWith('/HoverZoomImage')) return { default: () => null, __esModule: true }
    if (name.includes('/services/') || name.includes('/utils/')) return {}
    throw new Error(name)
  },
}
vm.runInNewContext(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 } }).outputText, sandbox)
const Modal = moduleMock.exports.default
for (const category of ['tablet', 'vrar', 'new_category', null]) {
  const html = renderToStaticMarkup(React.createElement(Modal, { open: true, onCancel() {}, defaultCategoryCode: category }))
  const fields = [...html.matchAll(/data-label="([^"]*)"/g)].map(m => m[1]).filter(x => x.trim())
  const expected = ['品类', '状态', '品牌', ...(['tablet', 'new_category'].includes(category) ? ['产品系列'] : []), '型号码', '型号名称']
  assert.deepEqual(fields.slice(0, expected.length), expected, `${category}: field order must match the marked design`)
  assert.equal(html.includes('品类扩展字段'), ['tablet', 'new_category'].includes(category), 'unconfigured categories must hide the whole empty section')
  assert(html.includes('新建品牌'), 'inline create-brand entry must remain reachable')
}
console.log('CreateModelModal rendered order and configured/unconfigured/new category visibility passed')

for (const cleanJobId of [undefined, 123]) {
  const html = renderToStaticMarkup(React.createElement(Modal, {
    open: true, onCancel() {}, defaultCategoryCode: 'tablet', cleanJobId,
  }))
  const required = [...html.matchAll(/data-label="([^"]+)" data-required="true"/g)].map(m => m[1])
  assert.deepEqual(required, cleanJobId ? ['品牌'] : ['品牌', '产品系列', '屏幕尺寸'])
  for (const name of ['产品系列', '屏幕尺寸', '屏幕类型']) assert(html.includes('data-label="' + name + '"'))
  for (const field of ['屏幕尺寸', '屏幕类型']) {
    assert(html.includes(`data-source="tablet/${cleanJobId ?? ''}/${field}"`))
  }
  assert.equal(html.includes('品类属性（选填）'), Boolean(cleanJobId))
  assert.equal(html.includes('>必填<'), !cleanJobId)
  const groups = Array.from(html.matchAll(/<div class="model-spec-grid">([\s\S]*?)<\/section><\/div>/g),
    group => Array.from(group[1].matchAll(/data-label="([^"]+)"/g), m => m[1]))
  assert.deepEqual(groups, cleanJobId ? [['屏幕尺寸', '屏幕类型']] : [['屏幕尺寸'], ['屏幕类型']])
}
const css = fs.readFileSync(path.join(__dirname, 'CreateModelDialog.css'), 'utf8')
const grid = css.match(/\.model-spec-grid\s*\{([^}]+)\}/)[1]
assert.match(grid, /display:\s*grid/)
assert.match(grid, /repeat\(auto-fill, minmax\(min\(100%, 220px\), 1fr\)\)/)
assert.match(grid, /column-gap:\s*12px/)
console.log('Responsive category specs retain task order and catalog groups')
