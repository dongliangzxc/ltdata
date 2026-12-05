const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')
const ts = require('typescript')
const moduleUnderTest = { exports: {} }
const source = fs.readFileSync(path.join(__dirname, '../../utils/modelReview.ts'), 'utf8')
new Function('exports', ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
}).outputText)(moduleUnderTest.exports)
const { cleanJobIdFromParam, isModelReviewCategory, modelReviewStatusFromParam, modelReviewUrl, modelSelectionFeedback, reviewTodoCount } = moduleUnderTest.exports
assert.equal(isModelReviewCategory('tablet'), true)
assert.equal(isModelReviewCategory('projector'), true)
for (const category of ['vrar', 'headphone', 'edu_tablet', 'eink_tablet', 'new_category']) {
  assert.equal(isModelReviewCategory(category), true, '用户要求所有品类共用分步流程，不再维护白名单')
}
for (const category of [undefined, null, '', '   ']) assert.equal(isModelReviewCategory(category), false)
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
assert.equal(modelReviewUrl(384), '/match?job_id=384&view=models')
assert.equal(modelReviewUrl(12, 'attrs_pending'), '/match?job_id=12&view=models&model_status=attrs_pending')
assert.equal(modelReviewStatusFromParam('confirmed'), 'confirmed')
assert.equal(modelReviewStatusFromParam('invalid&job_id=999'), 'all')
assert.equal(cleanJobIdFromParam('384'), 384)
for (const value of [null, '', '0', '-1', 'NaN', '1.5', '9007199254740992']) assert.equal(cleanJobIdFromParam(value), null)
for (const id of [0, -1, NaN, Infinity]) assert.throws(() => modelReviewUrl(id), RangeError)
console.log('model review category and manual-state messages passed')
