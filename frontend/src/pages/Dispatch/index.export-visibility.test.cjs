const fs = require('node:fs')
const path = require('node:path')
const assert = require('node:assert/strict')
const ts = require('typescript')

const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8')
const ast = ts.createSourceFile('index.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
let initializer
function walk(node) {
  if (ts.isVariableDeclaration(node) && node.name.getText(ast) === 'exportJobs') initializer = node.initializer.getText(ast)
  ts.forEachChild(node, walk)
}
walk(ast)
assert.ok(initializer)
const javascript = ts.transpileModule(`const jobs = ${initializer}`, {
  compilerOptions: { target: ts.ScriptTarget.ES2020 },
}).outputText
const readJobs = new Function('exportJobsData', 'useMemo', 'visibleCategoryCodes', `${javascript}; return jobs`)
const jobs = [
  { job_id: 1, category_code: null, month: 202611 },
  { job_id: 2, category_code: null, platform: 'jd' },
  { job_id: 3, category_code: 'headphone' },
]
assert.deepEqual(readJobs({ data: { items: jobs } }, fn => fn(), new Set(['headphone'])), jobs,
  'All jobs authorized by the backend must remain visible, including month/platform-only jobs')
assert.deepEqual(readJobs(undefined, fn => fn(), new Set()), [], 'Loading should show an empty list')
assert.match(source, /dataSource=\{exportJobs\}/, 'The table must display these jobs')
console.log('Dispatch export history retains authorized month/platform-only jobs')
