const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
const handler=source.slice(source.indexOf('  const applyReasonFilter ='),source.indexOf('  const { data: filteredData,'));
for(const input of ['  儿童1  ', '', '  ', '100%_off', '价格 < 100']){
 const state={};const env={};for(const name of ['ReasonInput','ReasonKeyword','FilteredNavigation','Page','SelectedFilteredIds','SelectedFilteredId','FilteredDetail'])env['set'+name]=x=>state[name]=x;
 vm.runInNewContext(ts.transpileModule(handler+'\nglobalThis.run=applyReasonFilter;', {compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,env);env.run(input);
 assert.equal(state.ReasonKeyword,input.trim());assert.equal(state.ReasonInput,input.trim());assert.equal(state.FilteredNavigation,null);assert.equal(state.Page,1);assert.equal(state.SelectedFilteredIds.size,0);assert.equal(state.SelectedFilteredId,null);assert.equal(state.FilteredDetail,null);
}
for(const name of ['filteredSelectionScope','filteredQueryKey'])assert.match(source,new RegExp(`const ${name} = JSON.stringify\\([^\\n]*reasonKeyword`));
assert.match(source,/refreshDeps: \[selectedJobId, keyword, searchBy, page, activeTab, sortBy, reasonKeyword\]/);
assert.match(source,/reason_keyword: activeTab === 'filtered' \? reasonKeyword \|\| undefined : undefined/);
assert.match(source,/onSearch=\{applyReasonFilter\}/);assert.match(source,/if \(!e.target.value\) applyReasonFilter\(''\)/);
const content=JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'));
const block=content.sections.find(s=>s.id==='review').blocks.find(b=>b.title==='干扰项过滤：排序、销量与恢复');
for(const text of ['过滤原因','关键词','500字符','整体排序后分页','清空输入立即取消','未记录原因','不改规则和历史原因'])assert.ok(block.text.includes(text),text);
console.log('Reason filtering: submit/clear normalization, pagination, selection/detail reset, query identity and manual passed');
