const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const vm = require('node:vm')
const read = file => fs.readFileSync(path.join(__dirname,file),'utf8')
const source = read('components/AttributeChecks.tsx')
const page = read('index.tsx')
const ast = ts.createSourceFile('checks.tsx', source, ts.ScriptTarget.Latest, true, ts.ScriptKind.TSX)
const fn=ast.statements.find(node=>node.name?.text==='togglePayload')
const toggle=vm.runInNewContext(ts.transpileModule(fn.getText(ast)+';togglePayload',{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText)
const disabled=toggle({id:12,category_code:'lock',name:'静脉',version:3,enabled:true},false)
assert.equal(disabled.enabled,false)
assert.equal(disabled.version,3)
assert(!('category_code' in disabled || 'id' in disabled))
function handler(component,name,ctx) {
  const fn = ast.statements.find(node => node.name?.text === component)
  const def = fn.body.statements.flatMap(n => n.declarationList?.declarations || []).find(n=>n.name.text===name)
  return vm.runInNewContext(ts.transpileModule('('+def.initializer.getText(ast)+')',{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,ctx)
}
;(async()=>{
  const requests = [], changes=[], results=[], warnings=[]
  const c={url:'edit',seq:{current:0},setModel:()=>{},setPreview:p=>results.push(p),setSearch:()=>{},
    setReading:()=>{},setChanges:x=>changes.push(x),api:{get:()=>new Promise(resolve=>requests.push(resolve))}}
  const select=handler('TaskEditButton','select',c)
  const first=select(3),second=select(4)
  requests[1]({data:{model_id:4}})
  await second
  requests[0]({data:{model_id:3}})
  await first
  assert.equal(results.at(-1).model_id,4)
  assert.equal(changes.length,2)
  const pending=select(5)
  c.seq.current++
  requests[2]({data:{model_id:5}})
  await pending
  assert.equal(results.at(-1),undefined,'closed or switched task must discard a late preview')
  const mutations=[]
  const draft={url:'settings',condition:{field:'静脉',value:'掌静脉'},items:[{field:'静脉',value:'支持'}],
    name:'检查',editing:undefined,message:{warning:t=>warnings.push(t)},mutate:fn=>fn(),api:{post:(url,p)=>mutations.push(p)}}
  const save=handler('AttributeChecks','save',draft)
  save()
  assert.equal(mutations.length,0)
  draft.items=[{field:'指静脉开锁',value:'不支持'},{field:'掌静脉开锁',value:' '}]
  save()
  assert.equal(warnings.length,2)
  draft.items[1].value='支持'
  save()
  assert.deepEqual({...mutations[0].requirements},{指静脉开锁:'不支持',掌静脉开锁:'支持'})
  assert.match(page,/key: 'checks', label: '检查'/)
  assert.match(page,/争议原因（选填/)
  assert.doesNotMatch(page,/disabled: !disputeReason/)
  const guide=read('../Manual/content.json')
  for(const term of ['属性匹配设置','掌静脉开锁（AP）','上一个自然月','恢复共享值','保存并确认','重新检查'])assert.ok(guide.includes(term))
  console.log('PASS rule payload and duplicate validation, stale model response, task navigation, manual')
})().catch(e=>{console.error(e);process.exitCode=1})
