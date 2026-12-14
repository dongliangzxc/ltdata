const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const content=JSON.parse(fs.readFileSync(path.join(__dirname,'content.json'),'utf8'));
const section=content.sections.find(x=>x.id==='review');
const note=section.blocks.find(x=>x.title==='干扰项过滤：排序、销量与恢复');
assert.ok(note);
for(const phrase of ['销量','过滤时间','整体排序后分页','第 1 页','两行','展开','收起','右上角','二次确认','立即仅对该商品执行匹配','不会自动发布','整体回滚','批量仅处理','检查并补齐','处理工作台权限'])assert.ok(note.text.includes(phrase),phrase);
console.log('Filtered queue manual covers sorting, sales, expansion, header actions, recovery and permissions');
