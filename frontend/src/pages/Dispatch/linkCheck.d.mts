export interface Ranges {
  sales_min?: number
  sales_max?: number
  change_min?: number
  change_max?: number
}
export function linkHref(value: string): string | undefined
export function changeText(current: number, previous: number | null, percent: number | null): string
export function invalidRange(ranges: Ranges): string
