const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

const moduleUnderTest = { exports: {} }
const compiled = ts.transpileModule(fs.readFileSync(path.join(__dirname, 'filters.ts'), 'utf8'), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText
new Function('exports', compiled)(moduleUnderTest.exports)
const { buildUrlMappingFilters, buildUrlMappingDeleteScope, describeUrlMappingFilters } = moduleUnderTest.exports

// Disabled=false is a meaningful query value, and must survive list/count/bulk scopes.
const filters = buildUrlMappingFilters({
  category_code: 'camera', platform: 'jd', start_month: 202512, end_month: 202601, enabled: false,
})
const scope = buildUrlMappingDeleteScope(filters, { all: true, ids: [1, 21] })
assert.equal(scope.enabled, false)
assert.equal(scope.start_month, 202512)
assert.equal(scope.end_month, 202601)
assert.deepEqual(scope.exclude_ids, [1, 21])
assert.equal(Object.isFrozen(scope), true)
assert.deepEqual(describeUrlMappingFilters(scope).slice(-2), [
  ['确认月份范围', '2025-12 至 2026-01'], ['状态', '已禁用'],
])
assert.equal(describeUrlMappingFilters(scope).some(([label]) => label === '年份' || label === '月份'), false,
  'A selected month range should not be described alongside unrestricted legacy year/month filters')

const enabled = buildUrlMappingFilters({ category_code: 'headphone', enabled: true })
assert.equal(enabled.enabled, true)
assert.equal(describeUrlMappingFilters(enabled).at(-1)[1], '已启用')
const unrestricted = buildUrlMappingFilters({ category_code: 'camera' })
assert.equal(Object.hasOwn(unrestricted, 'enabled'), false)
assert.equal(Object.hasOwn(unrestricted, 'start_month'), false)
assert.equal(Object.hasOwn(unrestricted, 'end_month'), false)
assert.deepEqual(buildUrlMappingDeleteScope(filters, { all: false, ids: [] }).include_ids, [])

console.log('URL mapping month/status scope tests passed')

// Processing month must stay attached to list/count/delete/status snapshots.
const november = buildUrlMappingFilters({category_code:'camera',processing_month:202611,enabled:false})
assert.equal(buildUrlMappingDeleteScope(november,{all:true,ids:[]}).processing_month,202611)
assert(describeUrlMappingFilters(november).some(([k,v])=>k==='处理月份'&&v==='2026-11'))
const content = JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'))
const text = JSON.stringify(content.sections.find(s=>s.id==='mappings'))
for (const phrase of ['上一个月','2026年10月','恢复自动','人工启用也只匹配上月','每条数据的实际月份','未标注月份','历史库']) assert(text.includes(phrase),`Missing manual rule ${phrase}`)
