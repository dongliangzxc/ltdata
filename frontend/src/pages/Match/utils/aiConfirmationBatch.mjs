// Browser-owned serial batch: no implicit retries or requests after stop/unmount.
export async function runAiConfirmationBatch(ids, { request, shouldContinue, onResult }) {
  if (!ids.length || ids.length > 50 || ids.some(id => !Number.isSafeInteger(id) || id <= 0) || new Set(ids).size !== ids.length) throw new RangeError('请选择1至50条不同的有效记录')
  let processed = 0
  for (const id of ids) {
    if (!shouldContinue()) break
    let result, halt = false
    try { result = await request(id) }
    catch (error) {
      const detail = error?.response?.data?.detail
      result = { id, outcome: 'error', reason: typeof detail === 'string' ? detail : '请求失败，未确认本条；请刷新核对后重试' }
      halt = [401, 403, 429, 502, 503, 504].includes(error?.response?.status)
    }
    processed += 1
    onResult(result)
    if (halt) break
  }
  return { processed, total: ids.length }
}
