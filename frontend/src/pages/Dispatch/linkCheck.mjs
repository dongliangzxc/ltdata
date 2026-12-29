export function linkHref(value) {
  if (!/^https?:\/\//i.test(value)) return undefined
  try {
    return new URL(value).href
  } catch {
    return undefined
  }
}

export function changeText(current, previous, percent) {
  if (previous === null) return '无上月数据'
  if (previous === 0) return current === 0 ? '持平' : '上月为 0'
  if (percent === null) return '—'
  return `${percent > 0 ? '+' : ''}${percent.toFixed(2)}%`
}

export function invalidRange({ sales_min, sales_max, change_min, change_max }) {
  if (sales_min != null && sales_max != null && sales_min > sales_max) return '本月销量下限不能大于上限'
  if (change_min != null && change_max != null && change_min > change_max) return '销量环比下限不能大于上限'
  return ''
}
