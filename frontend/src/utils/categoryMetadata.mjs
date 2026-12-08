// The metadata API uses a partial category filter and paginates at 200 rows.
// Load every page, but only expose exact-category definitions to the form.
export async function loadCategoryMetadata(category, fetchPage, isCurrent = () => true) {
  const fields = []
  let loaded = 0
  for (let page = 1; isCurrent(); page += 1) {
    const response = await fetchPage({ category_code: category, page, page_size: 200 })
    if (!isCurrent()) return undefined
    if (!Array.isArray(response.items) || !Number.isInteger(response.total) || response.total < 0) {
      throw new Error('Invalid metadata response')
    }
    loaded += response.items.length
    fields.push(...response.items.filter(field => field.category_code === category))
    if (loaded >= response.total) return fields
    if (!response.items.length) throw new Error('Incomplete metadata response')
  }
  return undefined
}
