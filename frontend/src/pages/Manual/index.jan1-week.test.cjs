const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const manual=fs.readFileSync(path.join(__dirname,'content.json'),'utf8');
for(const text of ['包含1月1日','2026/12/28 → 2027W01','2027/1/4 → 2027W02','2026年只有52周','2023年有53周']) assert.ok(manual.includes(text),text);
assert.ok(!manual.includes('含1月4日'));
const upload=fs.readFileSync(path.join(__dirname,'../Upload/index.tsx'),'utf8');
assert.ok(upload.includes('含1月1日的一周为新年W01'));
