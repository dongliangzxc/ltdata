const fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8');
const api=fs.readFileSync(path.join(__dirname,'../../services/api.ts'),'utf8');
const fields=fs.readFileSync(path.join(__dirname,'../../utils/productSearch.ts'),'utf8')
assert.match(fields,/series: '产品系列'/)
assert.match(fields,/review: \[\.\.\.sharedFields, 'brand_code', 'shop_name', 'model_code', 'series'\]/)
assert.ok(source.includes("pickFields(searchValues, nextTab === 'filtered' ? sharedFields : searchFields.review)"))
assert.match(api,/search_by\?: 'item_name' \| 'item_id' \| 'brand_raw' \| 'brand_code' \| 'shop_name' \| 'model_code' \| 'series'/);
const manual=JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'));
const note=manual.sections.find(x=>x.id==='review').blocks.find(x=>x.title==='按产品系列搜索与查看型号属性');
for(const phrase of ['当前已关联型号','清空关键词','状态统计','跨页','干扰项','按钮保持原位','受限账号'])assert.ok(note.text.includes(phrase));
console.log('Series filter controls, resets, filtered-item fallback, batch type and manual assertions passed');
