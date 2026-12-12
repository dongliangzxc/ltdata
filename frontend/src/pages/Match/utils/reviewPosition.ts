// Keep the queue's displayed order, including sorting and filtering, after a write.
export function nextReviewPosition(before: number[], processedId: number, after: number[], total: number, page: number, pageSize = 20): { id: number | null; page: number; edge?: 'first' | 'last' } {
  const index = before.indexOf(processedId)
  if (index < 0) return { id: after[0] ?? null, page }
  const following = before.slice(index + 1).find(id => after.includes(id))
  if (following != null) return { id: following, page }
  // Removing the last visible row can pull the next page's first row into its slot.
  const slot = after.includes(processedId)
    ? after.indexOf(processedId) + 1
    : before.slice(0, index).filter(id => after.includes(id)).length
  if (after[slot] != null) return { id: after[slot], page }
  if (total > page * pageSize) return { id: null, page: page + 1, edge: 'first' }
  if (!after.length && total > 0) return { id: null, page: Math.min(page - 1, Math.ceil(total / pageSize)), edge: 'last' }
  // End of queue: stay near the completed row rather than wrap to the beginning.
  const previous = before.slice(0, index).reverse().find(id => after.includes(id))
  return { id: previous ?? after[after.length - 1] ?? null, page }
}
