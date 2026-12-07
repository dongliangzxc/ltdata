/** Keep a source price interval distinct from numeric pricing operations. */
export function productPriceText(raw?: string | null): string | null {
  if (!raw) return null
  return /\d\s*[-~～—–至]\s*\d/.test(raw) ? `${raw}（区间价，不参与单价计算）` : raw
}
