import type { PermissionKey, UserProfile } from '../services/api'

export type { PermissionKey }

export const PERMISSION_LABELS: Record<PermissionKey, string> = {
  data_management: '数据管理',
  processing_workbench: '处理工作台',
  product_management: '成品管理',
}

const PATH_PERMISSION_PREFIXES: Array<[string, PermissionKey]> = [
  ['/dispatch', 'data_management'],
  ['/rawdata', 'data_management'],
  ['/categories', 'data_management'],
  ['/metadata', 'processing_workbench'],
  ['/models', 'processing_workbench'],
  ['/brands', 'processing_workbench'],
  ['/url-mappings', 'processing_workbench'],
  ['/historical', 'processing_workbench'],
  ['/clean', 'processing_workbench'],
  ['/brand-clean', 'processing_workbench'],
  ['/model-review', 'processing_workbench'],
  ['/data-adjustment', 'processing_workbench'],
  ['/rules', 'processing_workbench'],
  ['/match', 'processing_workbench'],
  ['/match-results', 'processing_workbench'],
  ['/dashboard', 'product_management'],
  ['/monthly-reports', 'product_management'],
  ['/export', 'product_management'],
  ['/workbench', 'processing_workbench'],
]

export function hasPermission(user: UserProfile | null, permission?: PermissionKey) {
  if (!permission) return true
  if (!user) return false
  if (user.is_admin === 1) return true
  return user.permissions.includes(permission)
}

export function getDispatchExportCategories<T extends { value: string }>(user: UserProfile | null, categories: T[]): T[] {
  if (!hasPermission(user, 'data_management')) return []
  return categories.filter(category => user?.is_admin === 1
    || (user?.dispatch_export_categories?.includes(category.value)
      && (!user.category_permissions?.length || user.category_permissions.includes(category.value))))
}

export function canAccessPath(user: UserProfile | null, path: string) {
  if (!user) return false
  if (path === '/upload' || path.startsWith('/upload/')) return user.is_admin === 1
  if (path === '/manual') return true
  if (path === '/users') return user.is_admin === 1
  if (path === '/stats') return user.is_admin === 1
  if (path === '/countries' || path.startsWith('/countries/')) return user.is_admin === 1
  const match = PATH_PERMISSION_PREFIXES.find(([prefix]) => path === prefix || path.startsWith(`${prefix}/`))
  if (!match) return true
  return hasPermission(user, match[1])
}

export function getDefaultPath(user: UserProfile | null) {
  if (!user) return '/login'
  if (canAccessPath(user, '/upload')) return '/upload'
  if (hasPermission(user, 'data_management')) return '/dispatch'
  if (hasPermission(user, 'processing_workbench')) return '/metadata'
  if (hasPermission(user, 'product_management')) return '/dashboard'
  return '/manual'
}

export function getPostLoginPath(user: UserProfile | null, from?: unknown) {
  if (typeof from !== 'string' || !from.startsWith('/') || from.startsWith('//')) return getDefaultPath(user)
  const pathname = from.split(/[?#]/, 1)[0]
  return canAccessPath(user, pathname) ? from : getDefaultPath(user)
}
