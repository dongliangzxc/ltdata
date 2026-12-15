const fs = require('node:fs')
const path = require('node:path')
const vm = require('node:vm')
const assert = require('node:assert/strict')
const ts = require('typescript')

const source = fs.readFileSync(path.join(__dirname, 'index.tsx'), 'utf8')
const compiled = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020 },
}).outputText
const base = {
  month: 202610, category_code: 'router', category_name: '路由器', dispatched: 10,
  task_created: 10, task_count: 1, processed: 10, matched: 8, url_matched: 8,
  auto_matched: 0, confirmed: 0, excluded_ignored: 0, manual_excluded_ignored: 0,
  auto_excluded_ignored: 0, unknown_excluded_ignored: 0, system_filtered: 2,
  pending: 0, published: 0, last_processed_at: '2026-11-24 09:00:00', completed_at: '2026-11-24 09:00:00',
}
const progress = {
  ...base, dispatchable: 20, dispatched: undefined, uploaded_rows: 20,
  task_created: 20, processed: 20, matched: 16, url_matched: 16, system_filtered: 4,
  not_task_created: 0, not_processed: 0, task_no_result: 0,
  months: [], categories: [{ ...base, platform: 'jd' }, {
    ...base, platform: 'tmall', last_processed_at: '2026-11-24 10:00:00', completed_at: '2026-11-24 10:00:00',
  }],
}
const data = {
  progress, categories: [], monthly: [], sources: [],
  upload: { file_rows: 20, dedup_skipped_rows: 0 }, clean: {}, match: { text_only: 0, disputed: 0 },
  assets: { models: 0, brands: 0, url_mapping_sources: [] },
}
const exported = {}
let selectedPeriod = 'month'
let selectedWeek
let selectedMonth
let selectedPlatform = 'all'
let selectedCategories
let initialCategories
let stateIndex = 0
const jsx = (type, props) => ({ type, props: props ?? {} })
vm.runInNewContext(compiled, {
  exports: exported, URLSearchParams,
  require: name => {
    if (name === 'react') return {
      useMemo: fn => fn(), useEffect: () => {},
      useState: value => {
        const index = stateIndex++
        if (index === 5) initialCategories = value
        return [index === 5 ? selectedCategories : index === 6 ? selectedPlatform : index === 7 ? selectedMonth : index === 8 ? selectedPeriod : index === 9 ? selectedWeek : value,
          next => { if (index === 5) selectedCategories = next }]
      },
    }
    if (name === 'react/jsx-runtime') return { jsx, jsxs: jsx, Fragment: 'Fragment' }
    if (name === 'antd') return { Typography: { Text: 'Text' }, ...Object.fromEntries(
      ['Alert', 'Button', 'Card', 'Checkbox', 'Col', 'Collapse', 'Progress', 'Row', 'Select', 'Space', 'Statistic', 'Table', 'Tag']
        .map(component => [component, component]),
    ) }
    if (name === '@ant-design/icons') return { ReloadOutlined: 'ReloadOutlined' }
    if (name === 'ahooks') return { useRequest: () => ({ data, loading: false, refresh: () => {} }) }
    if (name === '../../services/api') return {}
    if (name === '../../utils/dataPeriod') return { formatWeek: value => value > 5 ? `${Math.floor(value / 100)}W${String(value % 100).padStart(2, '0')}` : `第${value}周` }
    if (name === '../../components/DataPeriodFilter') return { __esModule: true, default: 'DataPeriodFilter' }
    throw new Error(`Unexpected import: ${name}`)
  },
})
function render() {
  stateIndex = 0
  return exported.default()
}
function nodes(tree, predicate, found = []) {
  if (Array.isArray(tree)) tree.forEach(node => nodes(node, predicate, found))
  else if (tree && typeof tree === 'object') {
    if (predicate(tree)) found.push(tree)
    nodes(tree.props?.children, predicate, found)
  }
  return found
}
function textContent(tree) {
  if (Array.isArray(tree)) return tree.map(textContent).join('')
  if (tree && typeof tree === 'object') return textContent(tree.props?.children)
  return tree == null ? '' : String(tree)
}
function overviewProgress(tree, label) {
  return nodes(tree, node => node.type === 'Progress' && node.props['aria-label'] === label)[0].props.percent
}
function matchingRates(tree) {
  return [overviewProgress(tree, '匹配进度'), statistic(tree, '匹配进度（自动）')]
}
function statistic(tree, title) {
  return nodes(tree, node => node.type === 'Statistic' && node.props.title === title)[0].props.value
}

const tree = render()
assert.equal(statistic(tree, '已清理'), 20, 'system filtering contributes to displayed completion')
assert.equal(statistic(tree, '系统过滤'), 4, 'filtered records must be visible separately')
assert.equal(statistic(tree, '自动匹配'), 16, 'filtering must not inflate model matches')
assert.equal(statistic(tree, '清理占比'), 100)
assert.equal(statistic(tree, '自动已处理'), 20)
assert.equal(statistic(tree, '匹配进度（自动）'), 100, 'system filters contribute to automatic matching progress')
assert.equal(overviewProgress(tree, '处理进度'), 100, 'processing progress must remain separately visible')
assert.equal(overviewProgress(tree, '匹配进度'), 100, 'matching progress supplements processing progress')
const overviewCard = nodes(tree, node => node.type === 'Card' && node.props.title === '处理进度总览')[0]
const originalSummaryRow = nodes(overviewCard, node => node.type === 'Row')[0]
assert.deepEqual(nodes(originalSummaryRow, node => node.type === 'Statistic').map(node => node.props.title),
  ['上传入库数据总量（全部粒度）', '值得分发（分发条目）', '已清理', '清理占比'], 'preserve the original four overview metrics')
const detailCard = nodes(tree, node => node.type === 'Card' && node.props.title === '处理进度明细（月份 / 品类 / 平台）')[0]
const originalDetailRow = nodes(detailCard, node => node.type === 'Row')[0]
assert.deepEqual(nodes(originalDetailRow, node => node.type === 'Statistic').map(node => node.props.title),
  ['分发条数', '已入任务条数', '清洗任务数', '未入任务条数', '已清理', '未清理', '当前待处理', '整体清洗进度'],
  'matching progress must not displace original processing summary metrics')
const table = nodes(tree, node => node.type === 'Table')[0].props
const matchColumn = table.columns.find(col => col.key === 'match_rate')
const automaticCountColumn = table.columns.find(col => col.key === 'automatic_processed')
assert.equal(textContent(automaticCountColumn.render(null, table.dataSource[0])), '20')
assert.ok(!table.columns.some(col => col.key === 'model_match_rate'), 'remove the duplicate matching rate with manual confirmations')
assert.equal(table.columns.filter(col => col.key === 'match_rate').length, 1, 'only one matching progress column remains')
assert.ok(!textContent(tree).includes('型号匹配成功'), 'summaries and explanations must use the same automatic definition')
assert.ok(table.columns.every(col => !String(col.title).includes('含人工')), 'do not expose a second conflicting matching rate')
assert.equal(matchColumn.title, '匹配进度（自动）')
const excludedColumn = table.columns.find(col => col.dataIndex === 'excluded_ignored')
assert.ok(textContent(excludedColumn.render(5, { ...base, excluded_ignored: 5,
  manual_excluded_ignored: 2, auto_excluded_ignored: 1, unknown_excluded_ignored: 2 })).includes('人工 2 · 自动 1 · 来源未明 2'))
assert.ok(textContent(excludedColumn.render(5, { ...base, excluded_ignored: 5, unknown_excluded_ignored: undefined })).includes('人工 0 · 自动 0 · 来源未明 5'),
  'old cached payloads must not invent provenance')

assert.equal(matchColumn.render(null, table.dataSource[0]).props.percent, 100)
assert.equal(matchColumn.render(null, { ...base, dispatched: 20, task_created: 10, matched: 5, url_matched: 5 }).props.percent, 35,
  'automatic progress includes filtering and uses all selected dispatched rows')
assert.equal(matchColumn.render(null, { ...base, dispatched: 0 }).props.children, '无分发数据')
assert.ok(matchColumn.sorter({ ...base, url_matched: 100, dispatched: 1000 }, { ...base, url_matched: 1, dispatched: 2 }) < 0,
  'matching progress sorts by ratio rather than raw matches')
const mixedSources = { ...base, dispatched: 100, processed: 90, matched: 45,
  url_matched: 20, auto_matched: 10, confirmed: 15, excluded_ignored: 20,
  manual_excluded_ignored: 10, auto_excluded_ignored: 5, unknown_excluded_ignored: 5,
  system_filtered: 20, transferred_out: 5 }
assert.equal(matchColumn.render(null, mixedSources).props.percent, 55,
  'only automatic model matches, automatic exclusions and system filters count')
assert.equal(textContent(automaticCountColumn.render(null, mixedSources)), '55',
  'automatic count and rate must use the same numerator, excluding manual confirmations')
assert.ok(automaticCountColumn.sorter({ ...mixedSources, confirmed: 100, matched: 130 }, mixedSources) === 0,
  'manual confirmations do not affect the automatic count or its sorting')
assert.equal(matchColumn.render(null, { ...mixedSources, auto_excluded_ignored: undefined }).props.percent, 50,
  'missing exclusion provenance must not treat manual or unknown exclusions as automatic')
assert.equal(matchColumn.render(null, { ...mixedSources, system_filtered: undefined }).props.percent, 35,
  'old cache payloads may omit system filtering')
assert.ok(table.columns.some(col => col.key === 'task_rate'), 'task processing progress remains in the table')
assert.ok(table.columns.some(col => col.key === 'overall_rate'), 'overall processing progress remains in the table')
assert.equal(table.dataSource.length, 1, 'all-platform view aggregates the category')
assert.equal(table.dataSource[0].system_filtered, 4, 'aggregation must sum both platforms')
assert.equal(table.dataSource[0].completed_at, '2026-11-24 10:00:00', 'completion uses the latest time across platforms')
progress.categories[1].dispatched = 11
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource[0].completed_at, null,
  'one completed platform must not make an incomplete aggregate look finished')
progress.categories[1].dispatched = 10
const column = table.columns.find(col => col.dataIndex === 'system_filtered')
assert.equal(column.title, '系统过滤')
assert.equal(column.render(4), '4')
assert.equal(column.render(undefined), '0', 'old cached payloads remain renderable')

selectedPlatform = 'jd'
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource[0].system_filtered, 2)
selectedMonth = 202609
assert.equal(statistic(render(), '系统过滤'), 0, 'empty months must not retain the total filter count')
assert.equal(statistic(render(), '已清理'), 0)

// Automatic matching excludes manual confirmations but includes automatic exclusions and filters.
selectedMonth = undefined
const savedProgress = { ...progress }
Object.assign(progress, { dispatchable: 141454, processed: 128549, matched: 78780,
  url_matched: 60318, auto_matched: 0, confirmed: 18462, excluded_ignored: 16306,
  system_filtered: 33462, auto_excluded_ignored: 2991, manual_excluded_ignored: 13315, transferred_out: 1 })
const reported = render()
assert.equal(overviewProgress(reported, '处理进度'), 90.9)
assert.equal(overviewProgress(reported, '匹配进度'), 68.4)
assert.ok(!textContent(reported).includes('55.7'), 'do not retain the old manual-inclusive rate in the matching summary')
assert.ok(textContent(reported).includes('68.4% · 自动已处理 96,771 / 分发 141,454'),
  'matching bar text must use the same success numerator and percentage as its fill')
assert.equal(statistic(reported, '自动匹配'), 60318, 'manual confirmations remain a separate statistic')
assert.equal(statistic(reported, '人工/模型确认'), 18462)
progress.confirmed += 1000
progress.matched += 1000
progress.processed += 1000
progress.manual_excluded_ignored += 500
assert.equal(overviewProgress(render(), '匹配进度'), 68.4,
  'more manual confirmations and manual exclusions must not increase automatic progress')
progress.unknown_excluded_ignored = 100
assert.equal(overviewProgress(render(), '匹配进度'), 68.4, 'unknown source decisions are not automatic')
Object.assign(progress, savedProgress)

// During rolling deployment, the prior API/cache may omit the new field.
selectedMonth = undefined
selectedPlatform = 'all'
delete progress.system_filtered
progress.categories.forEach(row => { delete row.system_filtered })
assert.equal(statistic(render(), '系统过滤'), 0)
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource[0].system_filtered, 0)

// A transferred source item is handled there, while its model review continues elsewhere.
progress.transferred_out = 2
progress.categories.forEach(row => { row.transferred_out = 1 })
assert.equal(statistic(render(), '已转出'), 2)
assert.equal(overviewProgress(render(), '匹配进度'), 80, 'transfers and filters do not count as matching success')
const transferredTable = nodes(render(), node => node.type === 'Table')[0].props
assert.equal(transferredTable.dataSource[0].transferred_out, 2)
assert.equal(transferredTable.columns.find(col => col.dataIndex === 'transferred_out').render(1), '1')
selectedPlatform = 'jd'
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource[0].transferred_out, 1)
delete progress.transferred_out
assert.equal(statistic(render(), '已转出'), 0, 'rolling deployment remains compatible with the prior API')

// The category selector affects every progress metric and the detail table together.
progress.uploaded_rows = 100
progress.categories = [
  { ...base, platform: 'jd', dispatched: 20, task_created: 15, processed: 10, pending: 3,
    matched: 7, url_matched: 4, auto_matched: 2, confirmed: 1, excluded_ignored: 1,
    manual_excluded_ignored: 1, auto_excluded_ignored: 0, unknown_excluded_ignored: 0, system_filtered: 1, transferred_out: 1, published: 8 },
  { ...base, platform: 'tmall', dispatched: 10, task_created: 8, processed: 5, pending: 2,
    matched: 3, url_matched: 1, auto_matched: 1, confirmed: 1, excluded_ignored: 1,
    manual_excluded_ignored: 0, auto_excluded_ignored: 1, unknown_excluded_ignored: 0, system_filtered: 0, transferred_out: 1, published: 4 },
  { ...base, category_code: 'camera', category_name: '相机', platform: 'jd', dispatched: 50 },
  { ...base, month: 202609, platform: 'jd', dispatched: 5, task_created: 5,
    processed: 3, matched: 3, url_matched: 3, system_filtered: 0, pending: 1, published: 2 },
]
selectedPlatform = 'all'
selectedMonth = undefined
const selector = () => nodes(render(), node => node.type === 'Select'
  && node.props['aria-label'] === '筛选处理进度品类')[0].props
assert.equal(selector().mode, 'multiple')
assert.equal(JSON.stringify(selector().value.slice().sort()), JSON.stringify(['camera', 'router']),
  'categories loaded asynchronously must all start selected')
assert.equal(selector().maxTagPlaceholder(), '全部品类（2）')
selector().onChange(['router'])
assert.equal(statistic(render(), '值得分发（分发条目）'), 35)
assert.equal(statistic(render(), '已清理'), 18)
assert.equal(statistic(render(), '未入任务条数'), 7)
assert.equal(statistic(render(), '未清理'), 17)
assert.equal(statistic(render(), '已入任务未出结果'), 4)
assert.equal(statistic(render(), '自动匹配'), 11)
assert.equal(statistic(render(), '人工/模型确认'), 2)
assert.equal(statistic(render(), '已转出'), 2)
assert.equal(statistic(render(), '系统过滤'), 1)
assert.ok(textContent(render()).includes('人工 1 · 自动 1'), 'source counts sum across selected platforms and months')
assert.equal(statistic(render(), '清理占比'), 51.4)
assert.equal(overviewProgress(render(), '处理进度'), 51.4)
assert.deepEqual(matchingRates(render()), [37.1, 37.1], 'overview and detail match ratios sum counts before dividing')
assert.equal(statistic(render(), '自动已处理'), 13)
assert.equal(statistic(render(), '上传入库数据总量（全部品类、全部粒度）'), 100,
  'uploaded raw rows have no category dimension and must be labelled accordingly')
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource.length, 2)
assert.ok(nodes(render(), node => node.type === 'Table')[0].props.dataSource.every(row => row.category_code === 'router'))

selectedMonth = 202610
assert.equal(statistic(render(), '值得分发（分发条目）'), 30, 'month and category filters combine')
assert.equal(statistic(render(), '已清理'), 15)
assert.equal(statistic(render(), '匹配进度（自动）'), 33.3)
selectedPlatform = 'jd'
assert.equal(statistic(render(), '值得分发（分发条目）'), 30, 'detail platform view does not change overview scope')
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource.length, 1)
assert.deepEqual(matchingRates(render()), [33.3, 35], 'detail matching progress follows the platform filter')

selector().onChange([])
assert.equal(statistic(render(), '值得分发（分发条目）'), 0, 'clearing categories must not silently select all')
assert.equal(statistic(render(), '已清理'), 0)
assert.equal(statistic(render(), '清理占比'), 0)
assert.equal(overviewProgress(render(), '处理进度'), 0)
assert.equal(overviewProgress(render(), '匹配进度'), 0)
assert.equal(statistic(render(), '匹配进度（自动）'), 0)
assert.equal(statistic(render(), '自动已处理'), 0)
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource.length, 0)
const selectAll = nodes(selector().dropdownRender('menu'), node => node.type === 'Checkbox')[0].props
assert.equal(selectAll.checked, false)
selectAll.onChange({ target: { checked: true } })
assert.equal(selectedCategories, undefined, 'select all restores the unfiltered scope')
selector().onChange(['router', 'camera'])
assert.equal(selectedCategories, undefined, 'manually selecting every category also restores all mode')
progress.categories.push({ ...base, category_code: 'speaker', category_name: '音箱', platform: 'jd' })
assert.ok(selector().value.includes('speaker'), 'refreshing all mode automatically includes new categories')
selector().onChange(['router', 'speaker'])
assert.equal(statistic(render(), '值得分发（分发条目）'), 40, 'multiple selected categories are summed within the chosen month')
assert.equal(statistic(render(), '已清理'), 25)
assert.equal(selector().maxTagPlaceholder(), '已选 2 个品类')
const partialSelectAll = nodes(selector().dropdownRender('menu'), node => node.type === 'Checkbox')[0].props
assert.equal(partialSelectAll.checked, false)
assert.equal(partialSelectAll.indeterminate, true)

// New visits use exactly the 17 categories highlighted by the user.
const expectedDefaults = ['camera', 'smartwatch', 'power_bank', 'tablet', 'router', 'kids_smartwatch',
  'smart_speaker', 'dict_pen', 'soundbar', 'smart_lock', 'dashcam', 'projector', 'edu_tablet',
  'vrar', 'video_doorbell', 'smart_scale', 'eye_protection_lamp']
assert.equal(JSON.stringify([...initialCategories].sort()), JSON.stringify([...expectedDefaults].sort()))
selectedCategories = [...initialCategories]
selectedMonth = undefined
selectedPlatform = 'all'
progress.categories = []
assert.equal(selector().value.length, 0, 'do not show unavailable defaults while progress data loads')
progress.categories = expectedDefaults.map(code => ({ ...base, category_code: code, category_name: code, platform: 'jd' }))
progress.categories.push(...['headphone', 'bt_speaker', 'laptop'].map(code => ({
  ...base, category_code: code, category_name: code, platform: 'jd', dispatched: 1000, processed: 500,
})))
assert.equal(selector().value.length, 17, 'default categories become selected when async data arrives')
assert.equal(selector().maxTagPlaceholder(), '已选 17 个品类')
assert.ok(!selector().value.includes('headphone') && !selector().value.includes('bt_speaker'))
assert.equal(statistic(render(), '值得分发（分发条目）'), 170, 'default denominator excludes unselected categories')
assert.equal(statistic(render(), '已清理'), 170)
assert.equal(overviewProgress(render(), '处理进度'), 100)
assert.equal(overviewProgress(render(), '匹配进度'), 100)
assert.equal(nodes(render(), node => node.type === 'Table')[0].props.dataSource.length, 17)
selector().onChange([...expectedDefaults, 'headphone'])
assert.equal(statistic(render(), '值得分发（分发条目）'), 1170, 'users can add categories outside the defaults')
assert.equal(overviewProgress(render(), '处理进度'), 57.3)
selector().onChange([])
assert.equal(statistic(render(), '值得分发（分发条目）'), 0, 'clearing must not restore defaults')
const defaultCheckbox = nodes(selector().dropdownRender('menu'), node => node.type === 'Checkbox')[0].props
defaultCheckbox.onChange({ target: { checked: true } })
assert.equal(selector().value.length, 20, 'select all includes categories outside the defaults')
selectedCategories = [...initialCategories]
progress.categories = progress.categories.filter(row => row.category_code !== 'smart_scale')
assert.equal(selector().value.length, 16, 'missing categories do not create phantom selection tags')
console.log('platform stats filtering and accounting tests passed')

// New local-week records must not enter the monthly overview or collide across weeks.
progress.categories = [{ ...base, platform: 'jd', week_of_month: 0 },
  { ...base, platform: 'jd', week_of_month: 1, dispatched: 7, processed: 7 },
  { ...base, platform: 'jd', week_of_month: 2, dispatched: 11, processed: 11 }]
selectedCategories = undefined; selectedMonth = undefined; selectedPlatform = 'all'
selectedPeriod = 'month'; selectedWeek = undefined
assert.equal(statistic(render(), '值得分发（分发条目）'), 10)
selectedPeriod = 'week'
assert.equal(statistic(render(), '值得分发（分发条目）'), 18)
selectedWeek = 2
assert.equal(statistic(render(), '值得分发（分发条目）'), 11)
