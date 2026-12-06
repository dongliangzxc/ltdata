/** Display only: keep the original name available for editing. */
export function brandDisplay(name?: string | null, code?: string | null): string {
  return name?.trim() || code?.trim() || '-'
}
