export function coverageMonths(months = []) {
  // 与核对接口的 YYYYMM 校验一致，另排除核对页指定隐藏的存量月份。
  return [...new Set(months.filter(month =>
    Number.isInteger(month) && month >= 100001 && month <= 999912 &&
    month % 100 >= 1 && month % 100 <= 12 && month !== 209902
  ))].sort((a, b) => b - a)
}

export function formatCoverageChange(current, previous, ratio) {
  if (previous === null) return '无上月数据'
  if (previous === 0) return current === 0 ? '持平' : '上月为 0'
  return `${ratio > 0 ? '+' : ''}${(ratio * 100).toFixed(1)}%`
}
