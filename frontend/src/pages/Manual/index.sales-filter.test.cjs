const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const {renderManualMarkdown,searchSections}=await import('./manualTools.mjs');
 const content=JSON.parse(fs.readFileSync(path.join(__dirname,'content.json'),'utf8'));
 const rules=content.sections.find(x=>x.id==='rules');
 const text=JSON.stringify(rules);
 for(const keyword of ['启用销量条件','销量关系选择「等于」','缺失销量','当前入口不能限定为仅抖音或仅11月','应用规则并重新处理当前任务','不物理删除','原始数据当期销量'])assert.ok(text.includes(keyword),keyword);
 assert.ok(searchSections(content.sections,'销量为0').some(x=>x.id==='rules'));
 assert.equal(renderManualMarkdown(content),fs.readFileSync(path.resolve(__dirname,'../../../../docs/使用手册.md'),'utf8'));
 console.log('zero sales manual steps, scope, missing value semantics, search and generated document agree');
})().catch(e=>{console.error(e);process.exitCode=1});
