export function snapshotInterferenceSelection(ids: readonly number[]): readonly number[] {
  const unique = [...new Set(ids)]
  if (!unique.length || unique.length > 2000 || unique.some(id => !Number.isSafeInteger(id) || id <= 0)) {
    throw new Error('请选择 1 至 2000 条有效链接')
  }
  return Object.freeze(unique)
}

export function validInterferenceImportTime(value: string): boolean {
  if (!value) return true
  if (!/^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/.test(value)) return false
  const date = new Date(value.replace(' ', 'T') + 'Z')
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 19).replace('T', ' ') === value
}
