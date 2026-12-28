// One field owns its search. Invalidating immediately also protects the debounce gap.
export function createSpecSearch(load: (query: string) => Promise<string[]>,
  result: (values: string[]) => void, failure: () => void,
  schedule: typeof setTimeout = setTimeout, unschedule: typeof clearTimeout = clearTimeout) {
  let sequence = 0
  let timer: ReturnType<typeof setTimeout> | undefined
  function cancel() { sequence += 1; if (timer !== undefined) unschedule(timer); timer = undefined }
  return {
    cancel,
    search(query: string, browse = false) {
      cancel()
      const current = sequence
      result([])
      if ((!browse && !query.trim()) || query.trim().length > 200) return
      timer = schedule(() => {
        void load(query.trim()).then(values => { if (sequence === current) result(values) })
          .catch(() => { if (sequence === current) failure() })
      }, browse && !query.trim() ? 0 : 300)
    },
  }
}
export const enumValues = (value?: string | null) => Array.from(new Set((value ?? '').split(/[,，;；\n]/).map(s => s.trim()).filter(Boolean)))
