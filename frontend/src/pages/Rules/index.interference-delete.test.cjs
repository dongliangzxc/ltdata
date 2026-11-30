const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const result = { exports: {} }
const source = fs.readFileSync(path.join(__dirname, 'interferenceSelection.ts'), 'utf8')
new Function('exports', ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 } }).outputText)(result.exports)
const { snapshotInterferenceSelection, validInterferenceImportTime } = result.exports
const rows = [5, 1, 5, 22]
const snapshot = snapshotInterferenceSelection(rows)
assert.deepEqual(snapshot, [5, 1, 22])
rows.push(99)
assert.deepEqual(snapshot, [5, 1, 22], '预览后改变选择不能改变已确认范围')
assert.ok(Object.isFrozen(snapshot))
for (const invalid of [[], [0], [-1], [1.2], [NaN], [Infinity], ['1'], [true], Array.from({ length: 2001 }, (_, i) => i + 1)]) {
  assert.throws(() => snapshotInterferenceSelection(invalid))
}
assert.equal(snapshotInterferenceSelection(Array.from({ length: 2000 }, (_, i) => i + 1)).length, 2000)
for (const time of ['', '2026-11-30 14:39:07', '2024-02-29 00:00:00']) assert.ok(validInterferenceImportTime(time))
for (const time of ['2026-02-29 00:00:00', '2026-11-31 14:39:07', '2026-11-30 24:00:00', '2026-1-1 00:00:00', '2026-11-30T14:39:07']) assert.equal(validInterferenceImportTime(time), false)
const page = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8').split('function InterferenceLinkTab()')[1].split('// Tab 7:')[0]
assert.match(page, /preserveSelectedRowKeys: true/)
assert.match(page, /setSelectedRows\(\[\]\) \}, \[keyword, filterCategory, createdBy, importedAt\]/)
assert.match(page, /snapshotInterferenceSelection\(deleteRows.map/)
assert.match(page, /selectedRows.map\(row => \(\{ \.\.\.row \}\)\)/)
assert.match(page, /deleteSelectedInterferenceLinks\(ids\)/)
console.log('interference selection and import time tests passed')
