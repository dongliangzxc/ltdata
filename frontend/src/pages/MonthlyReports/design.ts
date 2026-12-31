export type Sheet = { name: string; row: string; column: string; metrics: string[] }
export type Design = { missing?: 'blank' | 'legacy_zero'; market?: string | null; basis: 'original' | 'corrected'; platforms: string[]; brands: string[]; sheets: Sheet[] }
export type Template = { id: number; version: number; name: string; design: Design }
export type Options = {
  markets?: string[]; months: number[]; brands: string[]; platforms: string[]; templates: Template[]
  fields: Record<string,string>; metrics: Record<string,string>
}
export type Preview = { headers: string[]; metrics: string[]; rows: [string, ...(number|null)[]][] }

export const initial = (): Design => ({
  basis: 'corrected', platforms: [], brands: [],
  sheets: [{ name: '品牌与平台', row: 'brand', column: 'platform', metrics: ['qty', 'qty_share'] }],
})

export function assign(sheet: Sheet, key: 'row' | 'column', value: string): Sheet {
  const other = key === 'row' ? 'column' : 'row'
  if (value && value === sheet[other]) {
    if (!sheet[key]) return sheet
    return { ...sheet, [other]: sheet[key], [key]: value }
  }
  return { ...sheet, [key]: value }
}

export function validate(design: Design, fields: Options['fields']) {
  const names = new Set<string>()
  for (const [i, s] of design.sheets.entries()) {
    const name = s.name.trim().toLowerCase()
    if (!name || name === 'history' || /^'|'$|[\\/:*?\[\]]/.test(name) || name.length > 31)
      return '请检查第 ' + (i + 1) + ' 张工作表的名称，不能留空或含 Excel 禁用字符'
    if (names.has(name)) return '工作表名称不能重复'
    names.add(name)
    if (!fields[s.row] || (s.column && !fields[s.column]) || s.row === s.column)
      return '请重新选择「' + s.name + '」的行列字段'
    if (!s.metrics.length) return '请为「' + s.name + '」选择至少一个指标'
  }
  return ''
}

export function formatted(value: number | null, key: string) {
  if (value === null) return '—'
  const digits = key === 'qty' ? 0 : 2
  return value.toLocaleString('zh-CN', {
    style: key.includes('_') ? 'percent' : 'decimal',
    minimumFractionDigits: digits, maximumFractionDigits: digits,
  })
}
