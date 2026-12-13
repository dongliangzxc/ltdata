export function templateMapping(columns: string[], mapping: Record<string, string>, platform?: string | null): Record<string, string> {
  if (!['amazon', 'shopee'].includes(platform ?? '')) return mapping
  const key = (column: string) => {
    const name = column.trim()
    if (name.includes('销售额') || name.includes('销额')) return '销售额'
    if (name.includes('价格')) return '价格'
    return name
  }
  const counts = new Map<string, number>()
  const templateCounts = new Map<string, number>()
  for (const col of columns) counts.set(key(col), (counts.get(key(col)) ?? 0) + 1)
  for (const col of Object.keys(mapping)) templateCounts.set(key(col), (templateCounts.get(key(col)) ?? 0) + 1)
  const normalized = Object.fromEntries(Object.entries(mapping).map(([col, target]) => [key(col), target]))
  return Object.fromEntries(columns.map(col => [col,
    (counts.get(key(col)) ?? 0) > 1 || (templateCounts.get(key(col)) ?? 0) > 1
      ? '__ext__' : (mapping[col] ?? normalized[key(col)] ?? '__ext__'),
  ]))
}
