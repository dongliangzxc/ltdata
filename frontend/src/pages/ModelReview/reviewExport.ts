import type { ModelReviewGroup } from '../../services/api'

type Page = { total: number; counts: Record<string, number>; items: ModelReviewGroup[] }

export function selectForExport(page: Page, status: string, action: string, rows: ModelReviewGroup[]) {
  // An explicit header click is different from manually checking the last row on a page.
  if (action === 'all' && status === 'model_pending' && rows.length && page.total > rows.length) {
    return { all_matching: true as const, expected_count: page.counts.model_pending, expected_groups: page.total }
  }
}

export function sameExportScope(page: Page, scope: NonNullable<ReturnType<typeof selectForExport>>) {
  return scope.expected_count === page.counts.model_pending && scope.expected_groups === page.total
}
