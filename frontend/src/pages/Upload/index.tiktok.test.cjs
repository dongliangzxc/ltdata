const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),ts=require('typescript')
const root=path.resolve(__dirname,'..')
function load(file,name){const source=fs.readFileSync(path.join(root,file),'utf8');const tree=ts.createSourceFile(file,source,ts.ScriptTarget.Latest,true,ts.ScriptKind.TSX);let node;function visit(n){if(ts.isVariableDeclaration(n)&&n.name.getText(tree)===name)node=n.initializer;ts.forEachChild(n,visit)}visit(tree);assert(node,name);const exports={};vm.runInNewContext(ts.transpileModule('exports.value='+node.getText(tree),{compilerOptions:{target:ts.ScriptTarget.ES2020}}).outputText,{exports});return exports.value}
for(const [file,name] of [['Upload/index.tsx','PLATFORM_LABEL'],['DataList/index.tsx','PLATFORM_LABEL'],['MatchResults/index.tsx','PLATFORM_LABELS']])assert.equal(load(file,name).tiktok,'TK（TikTok）')
for(const [file,name] of [['Dispatch/index.tsx','PLATFORM_OPTIONS'],['Clean/index.tsx','platformOptions'],['UrlMappings/index.tsx','PLATFORM_OPTIONS']])assert.equal(load(file,name).find(v=>v.value==='tiktok').label,'TK（TikTok）')
const exportsObject={};vm.runInNewContext(ts.transpileModule(fs.readFileSync(path.join(root,'../utils/productPrice.ts'),'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS}}).outputText,{exports:exportsObject})
assert.equal(exportsObject.productPriceText('RM118.12 - 199.83'),'RM118.12 - 199.83（区间价，不参与单价计算）')
assert.equal(exportsObject.productPriceText('RM22.23'),'RM22.23')
console.log('TK: platform choices/labels and RM source/range price display passed')
