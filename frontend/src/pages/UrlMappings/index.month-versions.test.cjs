const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path')
const data=JSON.parse(fs.readFileSync(path.join(__dirname,'../Manual/content.json'),'utf8'))
const chapter=JSON.stringify(data.sections.find(s=>s.id==='mappings'))
for(const phrase of ['按月份保留','2026年9月','2026年6月','不覆盖其他月份','同一平台 + 商品 ID','上月版本被人工禁用','人工启停只作用于选中的月份','历史上已被覆盖的月份无法凭空恢复'])assert(chapter.includes(phrase),phrase)
const source=fs.readFileSync(path.join(__dirname,'index.tsx'),'utf8')
for(const phrase of ['各月份映射独立保留','同月重复导入只更新该月','该链接没有上月版本时'])assert(source.includes(phrase),phrase)
console.log('Monthly retention and per-link fallback handbook/UI rules passed')

assert(fs.readFileSync(path.join(__dirname,'../Match/index.tsx'),'utf8').includes('只更新各记录实际月份对应版本'))
