const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),ts=require('typescript')
const read = file=>fs.readFileSync(path.join(__dirname,file),'utf8')
const source=read('index.tsx'), util={}
new Function('exports',ts.transpileModule(read('../../utils/productSearch.ts'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText)(util)
const {searchFields,archiveSearchFields,productParams,pickFields,sharedFields}=util
const values={matched_reason:'儿童1，价格',reason_keyword:'条件',brand_raw:'Sony'}
assert.deepEqual(productParams(values,searchFields.review),{search_by:'brand_raw',keyword:'Sony'})
assert.deepEqual(productParams({matched_reason:'儿童1'},searchFields.review),{})
assert.deepEqual(JSON.parse(productParams(values,archiveSearchFields).search_filters),{matched_reason:'儿童1，价格',brand_raw:'Sony'})
assert.deepEqual(pickFields(values,sharedFields),{brand_raw:'Sony'})
assert.ok(source.includes('productParams(searchValues, archiveSearchFields)'))
assert.ok(source.includes('productParams(searchValues, searchFields.review)'))
const reset=source.slice(source.indexOf('    setSummary(null)'),source.indexOf('  }, [selectedJobId])'))
assert.ok(reset.includes('setSearchValues({})'))
const note=JSON.parse(read('../Manual/content.json')).sections.find(s=>s.id==='review').blocks.find(b=>b.title==='干扰项过滤：排序、销量与恢复')
for(const t of ['右上角','搜索过滤原因','原因多词','包含任一条件','同时使用则取交集','其他队列的列表和统计'])assert.ok(note.text.includes(t))
console.log('Archive-only field map, multi-term and literal reason scopes and task reset passed')
