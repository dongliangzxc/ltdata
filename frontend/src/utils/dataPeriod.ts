/** Monday weeks use the year whose January 1 falls in the week. */
export const formatWeek = (value?: number | null): string => {
  if (!value) return '月度'
  return value > 5 ? `${Math.floor(value / 100)}W${String(value % 100).padStart(2, '0')}` : `第${value}周`
}

export const parseYearWeek = (value: string): number | undefined => {
  if (!/^[1-9]\d{3}W\d{2}$/.test(value)) return undefined
  const year = Number(value.slice(0, 4)), week = Number(value.slice(5))
  const last = new Date(Date.UTC(year, 11, 31))
  const first = new Date(Date.UTC(year, 0, 1))
  const firstMonday = first.getTime() - ((first.getUTCDay() + 6) % 7) * 86400000
  const maxWeek = Math.floor((last.getTime() - firstMonday + 86400000) / 604800000)
  return week >= 1 && week <= maxWeek ? year * 100 + week : undefined
}

/** Include adjacent years, legacy weeks and an explicitly searched or selected year. */
export const weekOptions = (selected: number[] = [], search = '', year = new Date().getFullYear()) => {
  const annual = [year - 1, year, year + 1].flatMap(y => Array.from({ length: 53 }, (_, i) => parseYearWeek(`${y}W${String(i + 1).padStart(2, '0')}`)).filter((v): v is number => v != null))
  const searched = parseYearWeek(search.trim().toUpperCase())
  return [...new Set([1, 2, 3, 4, 5, ...annual, ...selected, ...(searched ? [searched] : [])])].map(value => ({ value, label: formatWeek(value) }))
}

/** Decode URL/API period keys without dropping annual weeks on navigation. */
export const parseWeekScope = (value: string | null): number | undefined => {
  if (/^[1-5]$/.test(value ?? '')) return Number(value)
  const text = value ?? ''
  return parseYearWeek(/^\d{6}$/.test(text) ? `${text.slice(0, 4)}W${text.slice(4)}` : text)
}
