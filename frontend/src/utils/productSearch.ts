export const fieldLabels = {
  item_name: '商品名称', item_id: '商品ID', brand_raw: '原品牌', brand_code: '入库品牌',
  shop_name: '店铺', model_code: '型号', series: '产品系列', reason_keyword: '过滤原因', matched_reason: '原因多词',
}

export type ProductField = keyof typeof fieldLabels
export type ProductFilters = Partial<Record<ProductField, string>>
export const sharedFields = ['item_name', 'item_id', 'brand_raw'] as const
export const archiveSearchFields = [...sharedFields, 'matched_reason'] as const
export const searchFields = {
  review: [...sharedFields, 'brand_code', 'shop_name', 'model_code', 'series'],
  archive: [...sharedFields, 'reason_keyword', 'matched_reason'],
  brand: ['item_name', 'brand_raw', 'brand_code', 'shop_name', 'model_code'],
} as const
export type SearchMode = keyof typeof searchFields

export function pickFields(values: ProductFilters, fields: readonly ProductField[]): ProductFilters {
  const result: ProductFilters = {}
  for (const field of fields) if (values[field]) result[field] = values[field]
  return result
}

export function changeField(values: ProductFilters, field: ProductField, input: string, mode: SearchMode) {
  const next = { ...values }
  const value = input.trim()
  if (!value || (mode !== 'brand' && field !== 'reason_keyword' && /^[\s,，;；、]+$/.test(value))) {
    delete next[field]
  } else {
    next[field] = value
  }
  return next
}

// Keep the legacy single-field request and send a complete map for intersections.
// The archive reason stays separate because spaces and punctuation are literal.
export function productParams<T extends Exclude<ProductField, 'reason_keyword'>>(
  values: ProductFilters, fields: readonly T[],
) {
  const active = fields.filter(field => values[field])
  if (active.length === 1) return { search_by: active[0], keyword: values[active[0]] }
  if (active.length > 1) return { search_filters: JSON.stringify(pickFields(values, active)) }
  return {}
}
