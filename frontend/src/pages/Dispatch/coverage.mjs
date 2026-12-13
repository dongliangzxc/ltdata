export function formatCoverageChange(current, previous, ratio) {
  if (previous === null) return '无上月数据'
  if (previous === 0) return current === 0 ? '持平' : '上月为 0'
  return `${ratio > 0 ? '+' : ''}${(ratio * 100).toFixed(1)}%`
}
