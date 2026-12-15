const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
(async()=>{
 const content=JSON.parse(fs.readFileSync(path.join(__dirname,'content.json'),'utf8'));
 const {renderManualMarkdown,searchSections}=await import('./manualTools.mjs');
 const sections=searchSections(content.sections,'智能门锁历史属性名称兼容');
 assert.equal(sections.length,1);
 const markdown=renderManualMarkdown(content);
 for(const pair of ['续航方案→续航方式','人员监测→人员检测','人脸识别开锁→人脸识别','指静脉开锁→指静脉','掌静脉开锁→掌静脉'])assert(markdown.includes(pair));
 assert(markdown.includes('修复前生成的文件不会自动补齐，请重新导出'));
 assert.equal(markdown,fs.readFileSync(path.resolve(__dirname,'../../../../docs/使用手册.md'),'utf8'));
 console.log('PASS export historical specification names, search and manual source consistency');
})().catch(e=>{console.error(e);process.exitCode=1});
