import type { MatchMetadataSpec } from '../services/api'

export type CategoryMetadataSpec = MatchMetadataSpec & { category_code: string }
export function loadCategoryMetadata(
  category: string,
  fetchPage: (params: { category_code: string; page: number; page_size: number }) => Promise<{ items: CategoryMetadataSpec[]; total: number }>,
  isCurrent?: () => boolean,
): Promise<CategoryMetadataSpec[] | undefined>
