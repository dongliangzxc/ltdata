// 仅记住当前任务/品类中成功保存的选择；展开搜索框本身不能修改商品。
export function createRecentModelSelection() {
  let scope = ''
  let generation = 0
  let sequence = 0
  let savedSequence = 0
  let modelId: number | undefined
  return {
    enter(nextScope: string) {
      if (scope === nextScope) return
      scope = nextScope
      generation += 1
      savedSequence = 0
      modelId = undefined
    },
    beginSelection(nextModelId: number) {
      const startedGeneration = generation
      const startedSequence = ++sequence
      return () => {
        if (startedGeneration !== generation || startedSequence < savedSequence) return
        savedSequence = startedSequence
        modelId = nextModelId
      }
    },
    searchValue(options: { value: number; label: string }[]) {
      // 型号删除/不再可见时，不回填失效的旧文案。
      return options.find(option => option.value === modelId)?.label || ''
    },
  }
}
