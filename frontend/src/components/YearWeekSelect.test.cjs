const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript');
const compile=s=>ts.transpileModule(s,{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX,target:ts.ScriptTarget.ES2020}}).outputText;
const period={};vm.runInNewContext(compile(fs.readFileSync(path.join(__dirname,'../utils/dataPeriod.ts'),'utf8')),{exports:period});
let search='';const exported={};const jsx=(type,props)=>({type,props});
vm.runInNewContext(compile(fs.readFileSync(path.join(__dirname,'YearWeekSelect.tsx'),'utf8')),{exports:exported,require:n=>n==='react'?{useState:()=>[search,x=>search=x]}:n==='antd'?{Select:'Select'}:n==='react/jsx-runtime'?{jsx}:period});
let calls=[];const render=p=>exported.default({onChange:x=>calls.push(x),...p}).props;
let props=render({multiple:true,value:[202701]});assert.equal(props.mode,'multiple');assert.ok(props.options.some(o=>o.value===202701));assert.ok(!props.options.some(o=>o.value===202653));props.onChange([202701,202702]);assert.deepEqual(calls.pop(),[202701,202702]);
props.onSearch('2023w53');props=render({});assert.ok(props.options.some(o=>o.value===202353));assert.equal(props.mode,undefined);props.onChange(202353);assert.equal(calls.pop(),202353);props.onChange(undefined);assert.equal(calls.pop(),undefined);
props.onSearch('2026W53');props=render({});assert.ok(!props.options.some(o=>o.value===202653));
assert.ok(render({value:200401}).options.some(o=>o.value===200401));
for(const file of ['../pages/Dispatch/index.tsx','../pages/Workbench/index.tsx']){const source=fs.readFileSync(path.join(__dirname,file),'utf8');assert.ok(source.includes('YearWeekSelect'));assert.ok(!source.includes('options={WEEK_OPTIONS}'))}
console.log('Annual and legacy weeks: single/multiple, search, valid W53, invalid W53, old selection and clear passed');

for (const [value, expected] of [['2027W01',202701],['202701',202701],['2',2],['2026W53',undefined],['202653',undefined],[null,undefined]]) assert.equal(period.parseWeekScope(value),expected)
