export const isModelReviewCategory = (category?: string | null) => Boolean(category?.trim())

const modelReviewStatuses = ['all', 'pending', 'text_only', 'disputed', 'model_pending', 'attrs_pending', 'confirmed', 'ai_confirmed'] as const

export const modelReviewStatusFromParam = (value: string | null) => modelReviewStatuses.find(status => status === value) ?? 'all'

export function cleanJobIdFromParam(value: string | null) {
  if (!value || !/^\d+$/.test(value)) return null
  const id = Number(value)
  return Number.isSafeInteger(id) && id > 0 ? id : null
}

export function modelReviewUrl(job: number, status: string | null = null) {
  if (!Number.isSafeInteger(job) || job <= 0) throw new RangeError('清洗任务编号无效')
  const params = new URLSearchParams({ job_id: String(job), view: 'models' })
  const tab = modelReviewStatusFromParam(status)
  if (tab !== 'all') params.set('model_status', tab)
  return `/match?${params.toString()}`
}

export function reviewTodoCount(counts: Partial<Record<'pending' | 'text_only' | 'disputed' | 'model_pending' | 'attrs_pending', number>>) {
  return (counts.pending ?? 0) + (counts.text_only ?? 0) + (counts.disputed ?? 0)
    + (counts.model_pending ?? 0) + (counts.attrs_pending ?? 0)
}

export function modelSelectionFeedback(status: string) {
  return status === 'model_pending' ? '型号已保存，等待机型核对；可进入「只补型号」导出核对'
    : status === 'attrs_pending' ? '机型已核对，等待补属性'
      : '已人工确认'
}
