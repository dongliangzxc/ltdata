const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const vm = require('node:vm')
const src = fs.readFileSync(path.join(__dirname, 'CreateBrandModal.tsx'), 'utf8')
const {outputText} = ts.transpileModule(src.slice(src.indexOf('const trimOrUndefined'),src.indexOf('export default'))+
  src.slice(src.indexOf('  const handleOk'),src.indexOf('  return (\n    <Modal'))+';globalThis.submit = handleOk',
  {compilerOptions:{target:ts.ScriptTarget.ES2020}})
const calls=[], chosen=[], created=[]
const ctx={pending:undefined,submitting:{current:false},generation:{current:1},modelCategory:'laptop',allowAlias:true,
  form:{validateFields:async()=>({brand_code:' TLXT ',brand_name:'改名',alias_name:'新别名'}),resetFields(){}},
  setPending:v=>ctx.pending=v, setSaving(){},message:{success(){}},onCreated:v=>created.push(v),
  createBrand:async data=>({data}),onChosen:v=>chosen.push(v),
  chooseModelBrand:async body=>{
    calls.push(body)
    return {data:{brand_id:3,brand_code:'TLXT',brand_name:'原名',action:body.confirm_brand_id?'linked':'confirm'}}
  }}
vm.runInNewContext(outputText,ctx)
;(async()=>{
  await Promise.all([ctx.submit(),ctx.submit()])
  assert.equal(calls.length,1)
  assert.equal(calls[0].brand_code,'TLXT')
  assert.equal(chosen.length,0)
  assert.equal(ctx.pending.brand_id,3)
  await ctx.submit()
  assert.equal(chosen.length,1)
  assert.equal(calls[1].confirm_brand_id,3)
  assert.equal(calls[1].category_code,'laptop')
  assert.equal(calls[1].brand_name,'原名')
  assert.equal(calls[1].alias_name,null)
  ctx.pending=undefined
  ctx.chooseModelBrand=async()=>{ctx.generation.current++;return {data:{action:'selected'}}}
  await ctx.submit()
  assert.equal(chosen.length,1)
  ctx.submitting.current=false
  ctx.modelCategory=undefined
  await ctx.submit()
  assert.equal(created[0].alias_name,'新别名')
  const content=require('../pages/Manual/content.json')
  const {searchSections}=await import('../pages/Manual/manualTools.mjs')
  const ids=searchSections(content.sections,'关联并选用').map(s=>s.id)
  for(const id of ['models','model-review','brands']) assert(ids.includes(id),id)
})().catch(e=>{console.error(e);process.exitCode=1})
