type SalesRow = { id: number; sales_qty?: number | null }

// Keep only checked rows when paging. Review IDs and archive IDs are independent.
export function selectedSales(
  selected: ReadonlySet<number>, rows: SalesRow[], previous: ReadonlyMap<number, number>,
) {
  const quantities = new Map<number, number>()
  for (const row of rows) {
    if (selected.has(row.id)) quantities.set(row.id, row.sales_qty ?? 0)
  }
  let total = 0
  for (const id of selected) {
    const qty = quantities.get(id) ?? previous.get(id)
    if (qty == null) continue
    quantities.set(id, qty)
    total += qty
  }
  // Never present a partial sum if the server retained unseen batch failures.
  return { quantities, total: quantities.size === selected.size ? total : undefined }
}
