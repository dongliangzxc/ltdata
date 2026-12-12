const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const React = require('react')
const { renderToStaticMarkup } = require('react-dom/server')
const ts = require('typescript')
const vm = require('node:vm')
const source = fs.readFileSync(path.join(__dirname, 'UploadWarnings.tsx'), 'utf8')
const moduleExports = {}
vm.runInNewContext(ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText, { exports: moduleExports, require })
const html = renderToStaticMarkup(React.createElement(moduleExports.UploadWarningDetails, { reports: [{
  filename: '202609_amazon_US.xlsx', total_rows: 1, affected_rows: 1, issue_count: 1,
  counts: { missing_required: 0, invalid_number: 1, invalid_month: 0 },
  samples: [{ row: 5, column: '实际价格(USD)', value: '--', field: 'price', message: '数字异常' }],
}] }))
assert(html.includes('行号对应原文件'))
assert(html.includes('第 4 行表头后的首条明细为第 5 行'))
assert(!html.includes('表头为第 1 行'))
assert(html.includes('实际价格(USD)'))
console.log('Warning details render original row numbers for fourth-row Amazon headers')
