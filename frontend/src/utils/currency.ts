/** Use server-calculated USD/CNY amounts and resolve other targets within the row's platform. */
export type CurrencyRow = {
  country_code?: string | null
  platform?: string | null
  currency_code?: string | null
  exchange_rate_month?: number | null
  exchange_rate_source?: string | null
  price?: number | null
  price_cny?: number | null
  price_usd?: number | null
  sales_amount?: number | null
  sales_amount_cny?: number | null
  sales_amount_usd?: number | null
}
export type CurrencyRate = { currency_code: string; rate_to_cny: number; rate_to_usd?: number | null; currency_symbol?: string | null }
export function platformCode(platform?: string | null): string {
  const text = (platform || '').trim().toLowerCase()
  return ({ '亚马逊': 'amazon', amz: 'amazon', '虾皮': 'shopee', tk: 'tiktok', tt: 'tiktok' } as Record<string, string>)[text] || text
}
export function formatCurrencyAmount(row: CurrencyRow, field: 'price' | 'sales_amount', target: string, rates: Record<string, CurrencyRate> = {}): string {
  const original = row[field]
  if (original == null) return '-'
  const display = (value: number | null | undefined, symbol = '') => value == null || !Number.isFinite(Number(value)) ? '未配置汇率' : symbol + Number(value).toLocaleString(undefined, { maximumFractionDigits: 2 })
  if (target === 'original') return display(original)
  if (target === 'CNY') return display(row[`${field}_cny`], '¥')
  if (target === 'USD' || target === 'US') return display(row[`${field}_usd`], '$')
  if (target === row.country_code) return display(original)
  const rate = rates[`${platformCode(row.platform)}:${target}`] || rates[target]
  const cny = row[`${field}_cny`]
  return rate?.rate_to_cny && cny != null ? display(cny / rate.rate_to_cny, rate.currency_symbol || '') : '未配置汇率'
}
export function rateDescription(row: CurrencyRow): string {
  if (row.country_code === 'CN') return '人民币原币（汇率1）'
  if (row.exchange_rate_month) return `${row.exchange_rate_month}（平台/国家最新）`
  if (row.exchange_rate_source === 'legacy') return '旧版国家汇率（无月度记录）'
  return '未配置汇率'
}
