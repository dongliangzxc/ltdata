const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')

const file = path.join(__dirname, 'CreateModelDialog.tsx')
const moduleExports = {}
new Function('require','exports',ts.transpileModule(fs.readFileSync(file,'utf8'), {
  compilerOptions: { jsx: ts.JsxEmit.ReactJSX, target: ts.ScriptTarget.ES2020, module: ts.ModuleKind.CommonJS }
}).outputText)(name => name.startsWith('react') ? require(name) : {}, moduleExports)
const { dialogLayout } = moduleExports
const defaults = dialogLayout(1600,true)
assert.deepEqual([defaults.width,defaults.form,defaults.preview],[960,592,296])
assert.equal(dialogLayout(1600,false).width,720)
assert.equal(dialogLayout(1600,false,200).width,480)
assert.equal(dialogLayout(1600,true,200).width,760)
assert.equal(dialogLayout(1600,true,5000).width,1568)
assert.equal(dialogLayout(1600,true,960,0).form,420)
assert.equal(dialogLayout(1600,true,960,1).preview,220)
assert.equal(dialogLayout(1600,true,1200,0.5).preview,564)
for (const viewport of [320,390,511,512,760,791,792,800,1024,1680,2560]) {
  for (const hasPreview of [true,false]) {
    for(const width of [undefined,0,720,960,1280,4096]) {
      for(const ratio of [undefined,-1,0,0.35,0.6,0.95,1,2]) {
        const layout = dialogLayout(viewport,hasPreview,width,ratio)
        assert(layout.width <= viewport - 32 && layout.width >= layout.min)
        assert.equal(layout.split,hasPreview && viewport >= 792)
        if (layout.split) {
          assert(layout.form >= 420 && layout.preview >= 220)
          assert.equal(layout.form + layout.preview + 48 + 24,layout.width)
        } else assert.equal(layout.form,layout.width - 48)
      }
    }
  }
}
console.log('CreateModelDialog width limits, split proportions, stacking and image-free layout passed')
