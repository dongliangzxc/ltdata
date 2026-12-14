const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const manual=JSON.parse(fs.readFileSync(path.join(__dirname,'content.json'),'utf8'));
const note=manual.sections.find(x=>x.id==='review').blocks.find(x=>x.title==='干扰项过滤：排序、销量与恢复');
for(const phrase of ['排除沉淀库','后续同品类','撤销','批量恢复','全选当前页','跨页勾选','500条','清空勾选','失败保留勾选','翻页保留勾选','条件或排序会清空勾选','实际恢复数量','不会自动发布'])assert.ok(note.text.includes(phrase),phrase);
console.log('Filtered actions manual semantics and boundaries passed');
