const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
const ui=fs.readFileSync(path.join(__dirname,'../../components/ProductSearch.tsx'),'utf8')
const helpers={}
new Function('exports',ts.transpileModule(fs.readFileSync(path.join(__dirname,'../../utils/productSearch.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText)(helpers)
const handler=source.slice(source.indexOf('  const applySearch ='),source.indexOf('  const { data: filteredData,'))
for(const input of ['  儿童1  ', '', '  ', '100%_off', '价格 < 100','，']){
 const state={},env={resetBatchSelection:()=>state.reset=true}
 for(const name of ['FilteredNavigation','SearchValues','Page','SelectedFilteredIds','SelectedFilteredId','FilteredDetail','ReviewNavigation','SelectedReviewId','ReviewDetail'])env['set'+name]=x=>state[name]=x
 const next=helpers.changeField({item_id:'01'},'reason_keyword',input,'archive')
 vm.runInNewContext(ts.transpileModule(handler+'\nglobalThis.run=applySearch;', {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,env)
 env.run(next)
 assert.equal(state.SearchValues.reason_keyword,input.trim()||undefined)
 assert.equal(state.SearchValues.item_id,'01')
 assert.equal(state.reset,true)
 assert.equal(state.Page,1)
 assert.equal(state.SelectedFilteredIds.size,0)
 assert.equal(state.SelectedFilteredId,null)
 assert.equal(state.FilteredDetail,null)
}
assert.ok(source.includes("reason_keyword: activeTab === 'filtered' ? searchValues.reason_keyword : undefined"))
assert.match(source,/filteredSelectionScope = JSON.stringify.*archiveParams/)
assert.match(source,/filteredQueryKey = JSON.stringify.*filteredSelectionScope/)
assert.match(source,/refreshDeps: \[filteredQueryKey\]/)
assert.doesNotMatch(source,/输入过滤原因关键词/)
assert.ok(ui.includes('maxLength={reason ? 500 : undefined}'))
assert.ok(ui.includes("if (reason && !e.target.value) submit('')"))
const content=JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'));
const block=content.sections.find(s=>s.id==='review').blocks.find(b=>b.title==='干扰项过滤：排序、销量与恢复');
for(const text of ['过滤原因','关键词','500字符','整体排序后分页','清空输入立即取消','未记录原因','不改规则和历史原因'])assert.ok(block.text.includes(text),text);
console.log('Reason filtering: submit/clear normalization, pagination, selection/detail reset, query identity and manual passed');
