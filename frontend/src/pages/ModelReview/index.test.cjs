const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const moduleUnderTest = { exports: {} }
const source = fs.readFileSync(path.join(__dirname, '../../utils/modelReview.ts'), 'utf8')
new Function('exports', ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText)(moduleUnderTest.exports)
const { isModelReviewCategory, modelSelectionFeedback, reviewTodoCount } = moduleUnderTest.exports
assert.equal(isModelReviewCategory('tablet'), true)
assert.equal(isModelReviewCategory('projector'), true)
for (const category of [undefined, null, '', 'headphone', 'edu_tablet', 'eink_tablet']) {
  assert.equal(isModelReviewCategory(category), false, '先在明确启用的两个品类提供分步流程')
}
assert.match(modelSelectionFeedback('model_pending'), /型号已保存，等待机型核对/)
assert.doesNotMatch(modelSelectionFeedback('model_pending'), /属性待补/, '完整型号也能选择先核对，不能把待核对状态等同于属性缺失')
assert.doesNotMatch(modelSelectionFeedback('model_pending'), /已人工确认/)
assert.match(modelSelectionFeedback('attrs_pending'), /已核对.*补属性/)
assert.equal(modelSelectionFeedback('confirmed'), '已人工确认')
assert.equal(reviewTodoCount({}), 0)
for (const status of ['pending', 'text_only', 'disputed', 'model_pending', 'attrs_pending']) {
  assert.equal(reviewTodoCount({ [status]: 2 }), 2, '任何未完成的复核阶段都不能显示为没有待办')
}
assert.equal(reviewTodoCount({ pending: 1, model_pending: 3, attrs_pending: 2 }), 6)
console.log('model review category and manual-state messages passed')
