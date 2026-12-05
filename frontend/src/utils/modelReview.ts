export const isModelReviewCategory = (category?: string | null) => category === 'tablet' || category === 'projector'

export function reviewTodoCount(counts: Partial<Record<'pending' | 'text_only' | 'disputed' | 'model_pending' | 'attrs_pending', number>>) {
  return (counts.pending ?? 0) + (counts.text_only ?? 0) + (counts.disputed ?? 0)
    + (counts.model_pending ?? 0) + (counts.attrs_pending ?? 0)
}

export function modelSelectionFeedback(status: string) {
  return status === 'model_pending' ? '型号已保存，属性待补；可进入「只补型号」导出核对后补属性'
    : status === 'attrs_pending' ? '机型已核对，等待补属性'
      : '已人工确认'
}
