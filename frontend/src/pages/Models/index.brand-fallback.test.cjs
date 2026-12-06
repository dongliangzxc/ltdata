const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const source = fs.readFileSync(path.resolve(__dirname, '../../utils/brandDisplay.ts'), 'utf8')
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
const mod = { exports: {} }
new Function('exports', 'module', code)(mod.exports, mod)
const { brandDisplay } = mod.exports
for (const name of [null, '', ' \t\n', '\u3000\u00a0']) {
  assert.equal(brandDisplay(name, '明基'), '明基')
}
assert.equal(brandDisplay(' 爱普生 ', 'EPSON'), '爱普生')
assert.equal(brandDisplay(null, null), '-')
assert.equal(brandDisplay(' ', ' '), '-')
for (const page of ['Models', 'UrlMappings', 'Dashboard']) {
  const text = fs.readFileSync(path.resolve(__dirname, `../${page}/index.tsx`), 'utf8')
  assert.match(text, /brandDisplay\(/, `${page} should use shared blank-safe brand display`)
}
console.log('Brand display null, blank, Unicode whitespace and name precedence passed')
