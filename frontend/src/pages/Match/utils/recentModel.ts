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
    displayOptions<T extends { value: number }>(options: T[], keyword: string): T[] {
      // 记忆只作为下拉推荐，输入框只显示用户实际输入；按ID保持同名型号隔离。
      const recent = options.find(option => option.value === modelId)
      return !keyword.trim() && recent ? [recent] : options
    },
  }
}
