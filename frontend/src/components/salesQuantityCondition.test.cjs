const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict'),ts=require('typescript');
const mod={exports:{}};
new Function('exports',ts.transpileModule(fs.readFileSync(path.join(__dirname,'salesQuantityCondition.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,target:ts.ScriptTarget.ES2020}}).outputText)(mod.exports);
const {salesConditionToFormValues:read,buildSalesCondition:build}=mod.exports;
assert.equal(build(read()),undefined);
for(const op of ['eq','lt','lte','gt','gte'])for(const value of [0,1,2147483647]){
 const condition={op,value};assert.deepEqual(build(read(condition)),condition);
 const state=read(condition);state.sales_enabled=false;assert.equal(build(state),undefined);
}
for(const condition of [{op:'between',min:0,max:0},{op:'between',min:0,max:2147483647}])assert.deepEqual(build(read(condition)),condition);
assert.equal(read().sales_value,0);assert.equal(read().sales_op,'eq');
for(const file of ['../pages/Rules/index.tsx','../pages/Match/components/InterventionRuleModal.tsx']){
 const s=fs.readFileSync(path.join(__dirname,file),'utf8');assert.match(s,/<SalesQuantityConditionFields \/>/);assert.match(s,/buildSalesCondition\(values\)/);assert.match(s,/salesConditionToFormValues\(/);
}
console.log('sales conditions roundtrip: zero, comparisons, range, disabled and both entry integrations passed');
