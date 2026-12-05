const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const exportsUnderTest = {}
new Function('exports', ts.transpileModule(fs.readFileSync(path.join(__dirname, 'permissions.ts'), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText)(exportsUnderTest)
const { getPostLoginPath } = exportsUnderTest
const operator = { is_admin: 0, permissions: ['processing_workbench'], category_permissions: ['tablet'] }
assert.equal(getPostLoginPath(operator, '/match?job_id=384&view=models&model_status=attrs_pending#current'), '/match?job_id=384&view=models&model_status=attrs_pending#current')
assert.equal(getPostLoginPath(operator, '/model-review?clean_job_id=384'), '/model-review?clean_job_id=384')
assert.equal(getPostLoginPath(operator, '/users?job_id=384'), '/metadata', 'Query parameters must not bypass the target page permission')
assert.equal(getPostLoginPath({ ...operator, permissions: [] }, '/match?job_id=384'), '/manual')
for (const from of [undefined, null, 384, {}, 'https://example.com', '//example.com', 'match?job_id=384']) {
  assert.equal(getPostLoginPath(operator, from), '/metadata')
}
console.log('Login return paths preserve task/view parameters and enforce the target page permission')
