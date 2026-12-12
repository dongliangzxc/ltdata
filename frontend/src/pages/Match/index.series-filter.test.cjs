const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
const api=fs.readFileSync(path.join(__dirname,'../../services/api.ts'),'utf8');
assert.match(source,/series: '产品系列'/);
assert.match(source,/series: '搜索产品系列'/);
assert.match(source,/\['item_name', 'item_id', 'brand_raw', 'brand_code', 'shop_name', 'model_code', 'series'\] as SearchBy\[\]/);
assert.match(source,/nextTab === 'filtered' && \['brand_code', 'shop_name', 'model_code', 'series'\].includes\(searchBy\)/);
assert.match(api,/search_by\?: 'item_name' \| 'item_id' \| 'brand_raw' \| 'brand_code' \| 'shop_name' \| 'model_code' \| 'series'/);
const controls=source.slice(source.indexOf('value={searchBy}'),source.indexOf('<Popover',source.indexOf('value={searchBy}')));
for(const action of ["setKeyword('')","setInputValue('')",'setPage(1)','resetBatchSelection()']) assert.ok(controls.includes(action));
const manual=JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'));
const note=manual.sections.find(x=>x.id==='review').blocks.find(x=>x.title==='按产品系列搜索与查看型号属性');
for(const phrase of ['当前已关联型号','清空关键词','状态统计','跨页','干扰项','按钮保持原位','受限账号'])assert.ok(note.text.includes(phrase));
console.log('Series filter controls, resets, filtered-item fallback, batch type and manual assertions passed');

assert.match(source,/nextTab === 'filtered'[\s\S]*?setSearchBy\('item_name'\)[\s\S]*?setKeyword\(''\)[\s\S]*?setInputValue\(''\)/);
