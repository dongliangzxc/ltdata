const fs = require('node:fs'), path = require('node:path'), cp = require('node:child_process')
const root = path.resolve(__dirname, '../..'), frontend = path.resolve(process.argv[2] ?? path.join(root, 'frontend'))
const out = process.env.QA_OUTPUT_DIR ?? path.join(root, 'outputs/overseas-fuzzy-20261213')
const files = cp.execFileSync('rg', ['--files', 'src', '-g', '*.test.cjs'], { cwd: frontend, encoding: 'utf8' }).trim().split('\n').sort()
const report = files.map(file => {
  const run = cp.spawnSync(process.execPath, [file], { cwd: frontend, encoding: 'utf8' })
  console.log(run.status === 0 ? 'PASS' : 'FAIL', file)
  return { file, status: run.status, output: run.stdout + run.stderr }
})
fs.writeFileSync(path.join(out, process.argv[3] ?? 'frontend-results.json'), JSON.stringify(report, null, 2))
console.log(`${report.filter(r => r.status === 0).length}/${report.length} files passed`)
process.exitCode = report.some(r => r.status !== 0) ? 1 : 0
