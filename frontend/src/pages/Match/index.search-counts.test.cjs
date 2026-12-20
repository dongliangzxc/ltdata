// Execute the actual statistics block with a request-hook boundary; no duplicated filter logic.
const fs = require('node:fs'), path = require('node:path'), vm = require('node:vm'), assert = require('node:assert/strict')
const ts = require('typescript')
const source = fs.readFileSync(process.env.QA_MATCH_SOURCE || path.join(__dirname, 'index.tsx'), 'utf8')
const block = source.slice(source.indexOf('  const hasSummaryFilter ='), source.indexOf('  const [modelOptions,'))
const code = ts.transpileModule(block + '\nglobalThis.result = { summaryView, hasSummaryFilter, summaryFilterParams };', { compilerOptions: { target: ts.ScriptTarget.ES2020 } }).outputText
function render(overrides = {}, data) {
  const context = { keyword: '雷鸟', categoryName: undefined, priceMin: null, priceMax: null, salesMin: null, salesMax: null, topBrandsOnly: false, isPowerBankJob: false, selectedJobId: 10, searchBy: 'item_name', TOP_BRANDS_LIMIT: 40, summary: { total: 20 }, ...overrides }
  context.rangeParams = {price_min:context.priceMin,price_max:context.priceMax,sales_min:context.salesMin,sales_max:context.salesMax}
  context.productSearchParams = overrides.productSearchParams ?? (context.keyword ? {keyword:context.keyword,search_by:context.searchBy} : {})
  context.sortBy='default'
  context.activeTab='pending'
  context.whiteLabelOnly=false
  let service, options
  context.useRequest = (fn, opts) => { service = fn; options = opts; return { data } }
  context.getMatchSummary = async (job, params) => ({ data: { total: 2, job, params } })
  vm.runInNewContext(code, context)
  return { ...context.result, service, options }
}
;(async () => {
  const globalSummary = { total: 20 }, first = render({ summary: globalSummary })
  assert.equal(first.options.ready, true)
  assert.ok(first.options.refreshDeps.includes(globalSummary), 'A successful task summary refresh must invalidate filtered counts for every mutation entry point')
  const payload = await first.service()
  assert.equal(payload.summary.total, 2)
  assert.equal(payload.summary.job, 10)
  assert.equal(payload.summary.params.keyword, '雷鸟')
  assert.equal(render({ summary: globalSummary }, payload).summaryView.total, 2)
  assert.equal(render({ selectedJobId: 11 }, payload).summaryView, null, 'A different job must not display cached counts')
  assert.equal(render({ keyword: '其他' }, payload).summaryView, null, 'A different keyword must not display cached counts')
  assert.equal(render({ searchBy: 'series' }, payload).summaryView, null, 'Search dimension is part of the request scope')
  const multi = render({productSearchParams:{search_filters:'{"item_id":"1","brand_raw":"QA"}'}},payload)
  assert.equal(multi.summaryView,null)
  assert.equal((await multi.service()).summary.params.search_filters,'{"item_id":"1","brand_raw":"QA"}')
  assert.equal(render({ priceMin: 0 }, payload).summaryView, null)
  assert.equal(render({ keyword: '', summary: globalSummary }, payload).summaryView, globalSummary, 'Clearing filters restores task totals immediately')
  assert.equal(render({ selectedJobId: undefined }).options.ready, false)
  assert.equal(render({ summary: null }).options.ready, false)
  assert.equal(render({ keyword: '' }).options.ready, false)
  for (const field of ['priceMin', 'priceMax', 'salesMin', 'salesMax']) {
    const r = render({ keyword: '', [field]: 0 })
    assert.equal(r.hasSummaryFilter, true, `${field}=0 must remain a real filter`)
    assert.ok(Object.values(r.summaryFilterParams).includes(0))
  }
  const after = render({ summary: { total: 20 } }, payload)
  assert.notEqual(first.options.refreshDeps[0], after.options.refreshDeps[0], 'Equal-valued task totals still invalidate per-status counts')
  assert.equal(after.summaryView.total, 2, 'Same-scope results remain visible during refresh')
  assert.equal(render({ keyword: '', topBrandsOnly: true, isPowerBankJob: true }).summaryFilterParams.top_brands, 40)
  assert.equal(render({ keyword: '', topBrandsOnly: true }).hasSummaryFilter, false)
  const reason = render({productSearchParams:{},summary:globalSummary})
  assert.equal(reason.hasSummaryFilter,false)
  assert.equal(reason.summaryView,globalSummary)
  assert.equal(reason.summaryFilterParams.keyword,undefined)
  assert.equal(reason.summaryFilterParams.search_filters,undefined)
  assert.doesNotMatch(source, /refreshViewSummary/, 'All mutation entry points share task-summary invalidation')
  console.log('Filtered summary invalidation, scope isolation, equal-total transitions, zero boundaries and clear-filter regression passed')
})().catch(e => { console.error(e); process.exitCode = 1 })
