const assert = require('node:assert/strict')
const fs = require('node:fs')
const path = require('node:path')

const modalPath = path.join(__dirname, 'CreateModelModal.tsx')
const apiPath = path.join(__dirname, '../services/api.ts')
const modalSource = fs.readFileSync(modalPath, 'utf8')
const apiSource = fs.readFileSync(apiPath, 'utf8')

assert.match(apiSource, /export type MetadataSpecPayload = \{/, 'api should expose typed metadata creation payload')
assert.match(apiSource, /category_code: string/, 'metadata payload should require category_code')
assert.match(apiSource, /spec_name: string/, 'metadata payload should require spec_name')
assert.match(apiSource, /spec_type: string/, 'metadata payload should require spec_type')
assert.match(apiSource, /export const createMetadata = \(data: MetadataSpecPayload\)/, 'createMetadata should accept MetadataSpecPayload')
assert.doesNotMatch(modalSource, /新建字段要求/, 'create-model modal should not own field requirement controls')
assert.doesNotMatch(modalSource, /搜索字段要求/, 'create-model modal should not own field requirement search')
assert.doesNotMatch(modalSource, /onMetadataChanged/, 'create-model modal should not manage field requirement refresh')
assert.doesNotMatch(modalSource, /createMetadata/, 'create-model modal should not create metadata records')
assert.match(modalSource, /品类属性 \/ 品类字段要求/, 'create-model modal should still render the category field block')

// Exercise the production loader, including pagination, exact scope, failures and stale responses.
;(async () => {
  const { loadCategoryMetadata } = await import('../utils/categoryMetadata.mjs')
  const calls = []
  const first = Array.from({ length: 200 }, (_, id) => ({ id, category_code: 'headphone', spec_name: `field_${id}` }))
  const last = [{ id: 201, category_code: 'headphone_case', spec_name: 'wrong' }, { id: 202, category_code: 'headphone', spec_name: 'wearing_type', required: true }]
  const fields = await loadCategoryMetadata('headphone', async params => {
    calls.push(params)
    return { items: params.page === 1 ? first : last, total: 202 }
  })
  assert.equal(fields.length, 201)
  assert.equal(fields.at(-1).spec_name, 'wearing_type')
  assert.equal(fields.some(f => f.spec_name === 'wrong'), false)
  assert.deepEqual(calls.map(c => [c.category_code, c.page, c.page_size]), [['headphone', 1, 200], ['headphone', 2, 200]])
  assert.deepEqual(await loadCategoryMetadata('empty', async () => ({ items: [], total: 0 })), [])
  await assert.rejects(loadCategoryMetadata('headphone', async () => { throw new Error('403') }), /403/)
  await assert.rejects(loadCategoryMetadata('headphone', async () => ({ items: [], total: 1 })), /Incomplete/)
  await assert.rejects(loadCategoryMetadata('headphone', async () => ({ items: null, total: 1 })), /Invalid/)
  await assert.rejects(loadCategoryMetadata('headphone', async () => ({ items: [], total: -1 })), /Invalid/)
  let current = true, release
  const pending = loadCategoryMetadata('headphone', () => new Promise(resolve => { release = resolve }), () => current)
  current = false
  release({ items: first, total: 200 })
  assert.equal(await pending, undefined, 'late category/closed-modal response must be discarded')
  let fetched = false
  assert.equal(await loadCategoryMetadata('headphone', async () => { fetched = true }, () => false), undefined)
  assert.equal(fetched, false)
  assert.match(modalSource, /metadataSeq !== metadataSeqRef.current/, 'validation must not submit after scope changes')
  assert.match(modalSource, /form.resetFields\(\[\['spec_values'\]\]\)/, 'clear previous category values')
  assert.match(modalSource, /whitespace: true/, 'whitespace is not a required attribute value')
  assert.match(modalSource, /disabled: !deferSpecs && !metadataReady/, 'loading/error must block complete creation')
  console.log('CreateModelModal metadata pagination, exact category, errors and stale requests passed')
})().catch(error => { console.error(error); process.exitCode = 1 })
