import axios from 'axios'
import { message } from 'antd'

const api = axios.create({
  baseURL: '/api',
  timeout: 600000,
})

// 请求拦截：自动携带 token
api.interceptors.request.use(config => {
  const token = localStorage.getItem('token')
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

api.interceptors.response.use(
  (res) => res,
  async (err) => {
    if (err?.code === 'ERR_CANCELED') return Promise.reject(err)
    if (err.response?.status === 409 && err.response.data?.code === 'upload_quality_review_required'
      && err.config?.url === '/upload/confirm') {
      const payload = typeof err.config.data === 'string' ? JSON.parse(err.config.data) : err.config.data
      if (err.config._uploadQualityRetried !== true) {
        const { reviewUploadWarnings } = await import('../pages/Upload/UploadWarnings')
        if (!await reviewUploadWarnings([err.response.data.report])) {
          throw new axios.CanceledError('已返回检查')
        }
        const retryConfig = { ...err.config, _uploadQualityRetried: true, data: { ...payload, quality_reviewed: true } }
        return api.request(retryConfig)
      }
    }
    if (err.response?.status === 401) {
      localStorage.removeItem('token')
      localStorage.removeItem('username')
      localStorage.removeItem('auth_user')
      window.location.href = '/login'
      return Promise.reject(err)
    }
    if ((err.config?.url?.endsWith('/model-review/export') || err.config?.url?.startsWith('/export/download/'))
      && err.response?.data instanceof Blob) {
      try { err.response.data = JSON.parse(await err.response.data.text()) } catch { /* Non-JSON proxy error */ }
    }
    const msg = err.response?.data?.detail || err.response?.data?.message || err.message || '请求失败'
    message.error(msg)
    return Promise.reject(err)
  }
)

export default api

export type PermissionKey = 'data_management' | 'processing_workbench' | 'product_management'

export interface UserProfile {
  id: number
  username: string
  name: string | null
  phone: string | null
  email: string | null
  is_active: number
  is_admin: number
  permissions: PermissionKey[]
  category_permissions: string[]
  dispatch_export_categories: string[]
  created_at: string
  updated_at?: string | null
  last_login_at?: string | null
}

export type ManagedUser = UserProfile

export interface CreateUserPayload {
  username: string
  password: string
  name?: string | null
  phone?: string | null
  email?: string | null
  is_active?: number
  is_admin?: number
  permissions?: PermissionKey[]
  category_permissions?: string[]
  dispatch_export_categories?: string[]
}

export interface UpdateUserPayload {
  name?: string | null
  phone?: string | null
  email?: string | null
  is_active?: number
  is_admin?: number
  permissions?: PermissionKey[]
  category_permissions?: string[]
  dispatch_export_categories?: string[]
}

interface ApiResponse<T> {
  code: number
  data: T
}

export const getMe = () => api.get<ApiResponse<UserProfile>>('/auth/me').then(r => r.data.data)
export const listUsers = (params?: { keyword?: string; is_active?: number; permission?: PermissionKey }) =>
  api.get<ApiResponse<ManagedUser[]>>('/users', { params }).then(r => r.data.data)
export const createUser = (payload: CreateUserPayload) => api.post<ApiResponse<ManagedUser>>('/users', payload).then(r => r.data.data)
export const updateUser = (id: number, payload: UpdateUserPayload) => api.patch<ApiResponse<ManagedUser>>(`/users/${id}`, payload).then(r => r.data.data)
export const resetUserPassword = (id: number, password: string) =>
  api.post<ApiResponse<{ id: number }>>(`/users/${id}/reset-password`, { password }).then(r => r.data.data)

// ─── Platform Stats（仅管理员） ───────────────────────────────
export interface PlatformStatsProgressCategory {
  week_of_month?: number
  month: number
  category_code: string | null
  category_name: string
  platform: string | null
  dispatched: number
  task_created: number
  task_count: number
  processed: number
  matched: number
  url_matched: number
  auto_matched: number
  confirmed: number
  excluded_ignored: number
  manual_excluded_ignored?: number
  auto_excluded_ignored?: number
  unknown_excluded_ignored?: number
  system_filtered: number
  transferred_out?: number
  pending: number
  published: number
  last_processed_at: string | null
  completed_at: string | null
}

export interface PlatformStatsProgressMonth {
  month: number
  dispatchable: number
  task_created: number
  task_count: number
  not_task_created: number
  processed: number
  not_processed: number
  matched: number
  url_matched: number
  auto_matched: number
  confirmed: number
  excluded_ignored: number
  manual_excluded_ignored?: number
  auto_excluded_ignored?: number
  unknown_excluded_ignored?: number
  system_filtered: number
  transferred_out?: number
  pending: number
  task_no_result: number
  published: number
  uploaded_rows: number | null
}

export interface PlatformStatsProgress {
  uploaded_rows: number | null
  dispatchable: number
  task_created: number
  task_count: number
  not_task_created: number
  processed: number
  not_processed: number
  matched: number
  url_matched: number
  auto_matched: number
  confirmed: number
  excluded_ignored: number
  manual_excluded_ignored?: number
  auto_excluded_ignored?: number
  unknown_excluded_ignored?: number
  system_filtered: number
  transferred_out?: number
  pending: number
  task_no_result: number
  published: number
  months: PlatformStatsProgressMonth[]
  categories: PlatformStatsProgressCategory[]
}

export interface PlatformStatsOverview {
  upload: {
    file_count: number
    file_rows: number
    raw_rows: number | null
    inserted_rows: number
    dedup_skipped_rows: number
    first_uploaded_at: string | null
    last_uploaded_at: string | null
  }
  clean: {
    task_total: number
    clean_finished: number
    has_pending: number
    processing: number
    failed: number
    row_in: number
    row_out: number
    row_filtered: number
    published_tasks: number
    published_rows: number
    archived: number
  }
  match: {
    total: number
    url_matched: number
    matched: number
    confirmed: number
    publishable: number
    publishable_distinct: number
    excluded: number
    ignored: number
    pending: number
    text_only: number
    disputed: number
    actionable: number
    auto_matched: number
  }
  progress: PlatformStatsProgress | null
  progress_at: string | null
  sources: Array<{ source: string; status: string; count: number }>
  categories: Array<{
    category_code: string | null
    category_name: string | null
    platform: string | null
    month: string | null
    tasks: number
    total: number
    publishable: number
    url_matched: number
    actionable: number
  }>
  monthly: Array<{
    month: string
    upload_files: number
    upload_rows: number
    tasks_created: number
    rows_in: number
    manual_reviewed: number
  }>
  assets: {
    url_mappings: number
    url_mappings_with_model: number
    url_mapping_sources: Array<{ source: string; count: number; with_model: number }>
    exclusions: number
    historical_mappings: number | null
    models: number
    brands: number
    users: number
    active_users: number
    login_users_30d: number
  }
  generated_at: string
  slow_counts_at: string | null
}

export const getPlatformStatsOverview = () =>
  api.get<ApiResponse<PlatformStatsOverview>>('/stats/overview').then(r => r.data.data)

export interface PlatformStatsProgressResponse {
  ready: boolean
  progress: PlatformStatsProgress | null
  computed_at: string | null
}

export const getPlatformStatsProgress = () =>
  api.get<ApiResponse<PlatformStatsProgressResponse>>('/stats/progress').then(r => r.data.data)

// ─── Translation ───────────────────────────────────────────
export interface TranslationStatus {
  enabled: boolean
  configured: boolean
  provider: string
  target_lang: string
}

export interface TranslationItem {
  source_hash: string
  source_text: string
  translated_text: string
}

export const getTranslationStatus = () =>
  api.get<TranslationStatus>('/translation/status')

export const translateTexts = (texts: string[], targetLang?: string) =>
  api.post<{
    provider: string
    target_lang: string
    translations: TranslationItem[]
  }>('/translation/translate', { texts, target_lang: targetLang })

// ─── Countries & Exchange Rates ─────────────────────────────
export interface CountryOption {
  code: string
  name_cn: string
  name_en: string | null
  currency_code: string
  currency_symbol: string | null
  region: 'domestic' | 'overseas'
}

export interface CountryItem extends CountryOption {
  id: number
  is_active: number
  sort_order: number
}

export interface ExchangeRateOption {
  platform?: string | null
  rate_month?: number | null
  rate_to_usd?: number | null
  country_code: string
  country_name: string
  currency_code: string
  currency_symbol: string | null
  rate_to_cny: number
}

export interface ExchangeRateItem extends ExchangeRateOption {
  id: number
  source: string
  operator: string | null
  remark: string | null
  updated_at: string | null
}

export interface MonthlyExchangeRateItem {
  id: number
  platform: string
  country_code: string
  country_name: string
  currency_code: string
  month: number
  rate_to_usd: number
  rate_to_cny: number
  is_current: boolean
  operator: string | null
  updated_at: string | null
}
export const listMonthlyExchangeRates = () => api.get<MonthlyExchangeRateItem[]>('/monthly-exchange-rates')
export const importMonthlyExchangeRates = (file: File) => {
  const data = new FormData()
  data.append('file', file)
  return api.post<{ inserted: number; updated: number; total: number }>('/monthly-exchange-rates/import', data)
}
export const downloadMonthlyExchangeRateTemplate = () => api.get<Blob>('/monthly-exchange-rates/template', { responseType: 'blob' })
export const deleteMonthlyExchangeRate = (id: number) => api.delete(`/monthly-exchange-rates/${id}`)

export const listCountryOptions = () =>
  api.get<CountryOption[]>('/countries/options')

export const listCountries = () =>
  api.get<CountryItem[]>('/countries')

export const createCountry = (payload: Omit<CountryItem, 'id'>) =>
  api.post<CountryItem>('/countries', payload)

export const updateCountry = (code: string, payload: Partial<Omit<CountryItem, 'id' | 'code'>>) =>
  api.put<CountryItem>(`/countries/${code}`, payload)

export const deleteCountry = (code: string) =>
  api.delete<CountryItem>(`/countries/${code}`)

export const listExchangeRateOptions = () =>
  api.get<ExchangeRateOption[]>('/exchange-rates/options')

export const listExchangeRates = (params?: { country_code?: string }) =>
  api.get<ExchangeRateItem[]>('/exchange-rates', { params })

export const createExchangeRate = (payload: { country_code: string; rate_to_cny: number; remark?: string }) =>
  api.post<ExchangeRateItem>('/exchange-rates', payload)

export const updateExchangeRate = (id: number, payload: { rate_to_cny?: number; remark?: string }) =>
  api.put<ExchangeRateItem>(`/exchange-rates/${id}`, payload)

export const deleteExchangeRate = (id: number) =>
  api.delete(`/exchange-rates/${id}`)

// ─── Upload ────────────────────────────────────────────────
export const uploadFile = (formData: FormData) =>
  api.post('/upload', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const downloadUploadSample = () =>
  api.get('/upload/sample-template', { responseType: 'blob' })

export interface UploadFileItem {
  week_of_month?: number
  id: number
  filename: string
  platform: string | null
  month_range: string | null
  row_count: number
  status: string
  template_id: number | null
  batch_key: string | null
  uploaded_at: string
  data_region: string | null
  country_code: string | null
  data_year: number | null
  data_month: number | null
  period_type?: 'month' | 'week'
  weeks?: number[]
}

export const listUploadFiles = (params?: {
  data_region?: string
  country_code?: string
  data_year?: number
}) => api.get<UploadFileItem[]>('/upload/files', { params })

export const deleteUploadFile = (fileId: number) => api.delete(`/upload/files/${fileId}`)

export const downloadUploadBatch = (batchKey: string) =>
  api.get(`/upload/batches/${encodeURIComponent(batchKey)}/download`, { responseType: 'blob' })

export const deleteUploadBatch = (batchKey: string) =>
  api.delete(`/upload/batches/${encodeURIComponent(batchKey)}`)

export const downloadUploadFile = (fileId: number) =>
  api.get(`/upload/files/${fileId}/download`, { responseType: 'blob' })

export interface UploadDownloadJob {
  job_id: number
  file_id: number
  status: 'pending' | 'running' | 'done' | 'error'
  progress: number
  filename: string | null
  download_url: string | null
  error_msg: string | null
  created_at: string | null
  finished_at: string | null
}

export const createUploadDownloadJob = (fileId: number) =>
  api.post<UploadDownloadJob>(`/upload/files/${fileId}/download-jobs`)

export const listUploadDownloadJobs = (params?: { file_ids?: number[] }) =>
  api.get<UploadDownloadJob[]>('/upload/download-jobs', {
    params: params?.file_ids?.length ? { file_ids: params.file_ids.join(',') } : undefined,
  })

export const getUploadDownloadJob = (jobId: number) =>
  api.get<UploadDownloadJob>(`/upload/download-jobs/${jobId}`)

// ─── Raw Data ──────────────────────────────────────────────
const rawDataRequestConfig = (params: Record<string, unknown>) => ({
  params,
  paramsSerializer: {
    serialize: (rawParams: Record<string, unknown>) => {
      const searchParams = new URLSearchParams()
      Object.entries(rawParams).forEach(([key, value]) => {
        if (value == null || value === '') return
        if (Array.isArray(value)) {
          value.forEach(item => {
            if (item != null && item !== '') searchParams.append(key, String(item))
          })
        } else {
          searchParams.append(key, String(value))
        }
      })
      return searchParams.toString()
    },
  },
})

export const listRawData = (params: Record<string, unknown>) => api.get('/rawdata', rawDataRequestConfig(params))

export const getRawStats = (params: Record<string, unknown>) => api.get('/rawdata/stats', rawDataRequestConfig(params))

export const getRawFilters = () => api.get('/rawdata/filters')

export const exportRawData = (params: Record<string, unknown>) =>
  api.get('/rawdata/export', { ...rawDataRequestConfig(params), responseType: 'blob' })

// ─── Clean ─────────────────────────────────────────────────
export interface CleanJobItem {
  week_of_month?: number
  id: number
  file_ids: number[]
  rules: Record<string, unknown>
  status: string
  row_in: number
  row_out: number
  row_filtered: number
  row_duplicated?: number | null
  dispatch_batch_id?: number | null
  dispatch_category_code?: string | null
  task_name?: string | null
  category_code?: string | null
  platform?: string | null
  month?: number | null
  source_scope?: Record<string, unknown> | null
  progress_stage?: string | null
  progress_processed?: number
  progress_total?: number
  execution_mode?: 'full' | 'incremental' | 'completion'
  execution_input_count?: number
  error_msg?: string | null
  can_retry?: boolean
  pending_count?: number | null
  disputed_count?: number | null
  confirmed_count?: number | null
  ignored_count?: number | null
  publishable_count?: number | null
  scope_desc?: string | null
  created_at: string
  updated_at?: string | null
}

export type CleanJobListView = 'active' | 'archived' | 'all'

export interface CleanPoolCategoryItem {
  category_code: string
  category_name: string | null
  platform: string | null
  current_batch_count: number
  pending_count: number
  active_job_count: number
}

export interface CleanMonthlyPoolItem {
  week_of_month?: number
  category_code: string
  category_name: string | null
  platform: string | null
  month: number
  dispatched_count: number
  pending_count: number
  queued_count: number
  existing_job_id: number | null
  existing_job_name: string | null
  existing_job_status: string | null
  has_reviewed_or_published: boolean
}

export interface UpsertMonthlyCleanTaskPayload {
  week?: number
  category_code: string
  platform: string
  month: number
  rules?: Record<string, unknown>
  force_reclean?: boolean
  force_rebuild?: boolean
}

export interface UpsertMonthlyCleanTaskResponse {
  job: CleanJobItem
  snapshot_count: number
  action: 'created' | 'appended'
  match_status: string
}

export interface CreateCleanTaskPayload {
  category_code: string
  platform?: string | null
  dispatch_batch_id?: number
  task_name?: string
  rules?: Record<string, unknown>
}

export interface CreateCleanTaskResponse {
  job: CleanJobItem
  snapshot_count: number
  match_status: string
}

export type RerunCleanTaskResult = {
  clean_job_id: number
  row_out: number
  filtered_count: number
  matched_count: number
  restored_confirmed_count: number
  restored_review_count?: number
  pending_count: number
}

export const runCleanJob = (payload: {
  file_ids: number[]
  rules: Record<string, unknown>
  dispatch_batch_id?: number
  dispatch_category_code?: string
}) =>
  api.post<CleanJobItem>('/clean/run', payload)

export const runDispatchBatchClean = (payload: {
  dispatch_batch_id: number
  rules: Record<string, unknown>
}) =>
  api.post<{ dispatch_batch_id: number; jobs: CleanJobItem[] }>('/clean/run-dispatch-batch', payload)

export const getCleanPoolSummary = (params?: { dispatch_batch_id?: number }) =>
  api.get<CleanPoolCategoryItem[]>('/clean/pool/summary', { params })

export const getCleanMonthlyPool = (params?: {
  category_code?: string
  platform?: string
  month?: number
  limit?: number
  period_type?: 'month' | 'week'
  week?: number
}) => api.get<CleanMonthlyPoolItem[]>('/clean/pool', { params })

export const upsertMonthlyCleanTask = (payload: UpsertMonthlyCleanTaskPayload) =>
  api.post<UpsertMonthlyCleanTaskResponse>('/clean/tasks/upsert-period', payload)

export const createCleanTask = (payload: CreateCleanTaskPayload) =>
  api.post<CreateCleanTaskResponse>('/clean/tasks', payload)

export type CleanJobProgress = Pick<CleanJobItem, 'id' | 'status' | 'progress_stage' | 'progress_processed' | 'progress_total' | 'execution_mode' | 'execution_input_count' | 'error_msg' | 'can_retry' | 'updated_at'>

export const getCleanJobProgress = async (ids: number[]): Promise<CleanJobProgress[]> => {
  const requests = []
  for (let start = 0; start < ids.length; start += 200) {
    requests.push(api.get<CleanJobProgress[]>('/clean/jobs/progress', { params: { ids: ids.slice(start, start + 200).join(',') } }))
  }
  return (await Promise.all(requests)).flatMap(response => response.data)
}

export const retryCleanTask = (id: number) => api.post<CleanJobItem>(`/clean/tasks/${id}/retry`)

export interface CleanTaskCompletion {
  job_id: number
  new_items: number
  missing_results: number
  match_status?: 'queued' | 'unchanged'
}

export const checkCleanTaskCompletion = (id: number) =>
  api.get<CleanTaskCompletion>(`/clean/tasks/${id}/completion`)

export const completeCleanTask = (id: number) =>
  api.post<CleanTaskCompletion>(`/clean/tasks/${id}/completion`)

export const downloadSupplementTemplate = () =>
  api.get<Blob>('/clean/supplement-template', { responseType: 'blob' })

export interface SupplementCleanTaskResult {
  job_id: number
  match_status?: 'queued' | 'done'
  status?: string
  file_id: number | null
  total_rows: number
  inserted_rows: number
  reused_rows?: number
  duplicate_rows: number
  appended_items: number
  matched_count: number
  pending_count: number
  row_in: number
  row_out: number
  row_filtered: number
}

export const supplementCleanTask = (jobId: number, formData: FormData) =>
  api.post<ApiResponse<SupplementCleanTaskResult>>(`/clean/tasks/${jobId}/supplement`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  }).then(r => r.data.data)

export const listCleanJobs = (params?: {
  period_type?: 'month' | 'week'
  week?: number
  category_code?: string
  platform?: string
  month?: number
  view?: CleanJobListView
  sort_by?: 'created_at' | 'updated_at'
  order?: 'asc' | 'desc'
  limit?: number
  offset?: number
}) => api.get<CleanJobItem[]>('/clean/jobs', { params })

export const deleteCleanJob = (jobId: number) =>
  api.delete<CleanJobItem>(`/clean/jobs/${jobId}`)

export const previewCleanJob = (jobId: number, params?: Record<string, unknown>) =>
  api.get(`/clean/jobs/${jobId}/preview`, { params })

export type CleanMatchedGroup = 'mapping' | 'interference_link' | 'interference_archive' | 'duplicates' | 'other'

export type CleanAccounting = {
  input_count: number
  retained_count: number
  filtered_count: number
  duplicate_count: number
  audit_complete: boolean
  difference: number | null
  status: 'balanced' | 'mismatch' | 'legacy' | 'processing' | 'failed'
}

export type CleanMatchedItem = {
  id: number
  raw_data_id: number
  match_status?: string | null
  match_source?: string | null
  model_code?: string | null
  brand_code?: string | null
  series?: string | null
  matched_keyword?: string | null
  intervention_rule_name?: string | null
  matched_reason?: string | null
  clean_reason?: string | null
  item_name: string | null
  item_url: string | null
  brand_raw: string | null
  shop_name: string | null
  platform: string | null
  item_id: string | null
  country_code?: string | null
  currency_code?: string | null
  price: number | null
  price_raw?: string | null
  price_usd?: number | null
  sales_amount_usd?: number | null
  exchange_rate_month?: number | null
  exchange_rate_source?: string | null
  price_cny?: number | null
  sales_qty: number | null
  sales_amount: number | null
  sales_amount_cny?: number | null
  created_at?: string | null
  kept_raw_data_id?: number | null
  kept_item_name?: string | null
  kept_item_url?: string | null
  file_id?: number | null
  kept_file_id?: number | null
  dedup_basis?: string | null
  dedup_key?: { item_id?: string | null; month?: number | null; shop_name?: string | null } | null
}

export type CleanMatchedResponse = PaginatedResponse<CleanMatchedItem> & {
  group: CleanMatchedGroup
  counts: Record<CleanMatchedGroup, number>
  accounting?: CleanAccounting
}

export const listCleanJobMatched = (jobId: number, params: Record<string, unknown>) =>
  api.get<CleanMatchedResponse>(`/clean/jobs/${jobId}/matched`, { params })

export type BrandCleanRow = {
  history_brand?: string | null
  cleaned_data_id: number
  raw_data_id: number
  match_id: number | null
  platform: string | null
  item_name: string | null
  brand_raw: string | null
  brand_std: string | null
  sales_qty: number | null
  model_brand_code: string | null
  model_brand_name: string | null
  has_model: boolean
  brand_identified: number
  brand_std_manual: boolean
  editable: boolean
}

export type BrandCleanListResponse = PaginatedResponse<BrandCleanRow>

export type BrandCleanGroup = 'actionable' | 'unidentified_brand' | 'pending' | 'text_only' | 'disputed' | 'all'

export type BrandCleanSearchBy = 'item_name' | 'brand_raw' | 'brand_code' | 'shop_name' | 'model_code'

export const listCleanJobBrandRows = (
  jobId: number,
  params?: {
    keyword?: string
    search_by?: BrandCleanSearchBy
    search_filters?: string
    group?: BrandCleanGroup
    sort_by?: string
    page?: number
    page_size?: number
  },
) => api.get<BrandCleanListResponse>(`/clean/jobs/${jobId}/brand-rows`, { params })

export const excludeCleanJobBrandRows = (
  jobId: number,
  cleanedDataIds: number[],
  reason?: string,
) => api.post<{ excluded: number }>(`/clean/jobs/${jobId}/brand-rows/exclude`, {
  cleaned_data_ids: cleanedDataIds,
  reason,
})

export const updateCleanJobBrandRows = (
  jobId: number,
  items: { cleaned_data_id: number; brand_std: string | null }[],
) => api.patch<{ updated: number }>(`/clean/jobs/${jobId}/brand-rows`, { items })

export const rerunCleanTaskWithCurrentRules = (cleanJobId: number) =>
  api.post<RerunCleanTaskResult>(`/clean/tasks/${cleanJobId}/rerun-with-current-rules`)

export type SalesQuantityCondition =
  | { op: 'eq' | 'gt' | 'gte' | 'lt' | 'lte'; value: number }
  | { op: 'between'; min: number; max: number }

export interface InterventionRuleConditions extends Record<string, unknown> {
  sales_qty?: SalesQuantityCondition
  brand_in?: string[]
  item_name_contains_any?: string[]
  item_name_not_contains_any?: string[]
  category_name_contains_any?: string[]
  reference_price?:
    | { op: 'gt' | 'gte' | 'lt' | 'lte'; value: number }
    | { op: 'between'; min: number; max: number }
}

export interface InterventionRuleItem {
  id: number
  name: string
  category_code: string
  action: 'filter' | 'allow'
  priority: number
  conditions: InterventionRuleConditions
  summary: string
  is_active: number
  created_at: string
  updated_at?: string | null
}

export const listInterventionRules = (params?: { category_code?: string }) =>
  api.get<InterventionRuleItem[]>('/rules/intervention-rules', { params })

export const createInterventionRule = (payload: {
  name: string
  category_code: string
  action: 'filter' | 'allow'
  priority: number
  conditions: Record<string, unknown>
}) =>
  api.post<InterventionRuleItem>('/rules/intervention-rules', payload)

type UpdateInterventionRulePayload = Partial<Pick<
  InterventionRuleItem,
  'name' | 'action' | 'priority' | 'conditions' | 'is_active'
>>

export const updateInterventionRule = (id: number, payload: UpdateInterventionRulePayload) =>
  api.patch<InterventionRuleItem>(`/rules/intervention-rules/${id}`, payload)

export const deleteInterventionRule = (id: number) =>
  api.delete(`/rules/intervention-rules/${id}`)

export const getInterventionRuleCategoryCount = (category_code: string) =>
  api.get<{ category_code: string; count: number }>('/rules/intervention-rules/category-count', { params: { category_code } })

export const bulkDeleteInterventionRules = (category_code: string) =>
  api.post<{ category_code: string; deleted: number }>('/rules/intervention-rules/bulk-delete', { category_code })

// ─── Rules - Interference Links ─────────────────────────────
export interface InterferenceLinkItem {
  id: number
  url: string
  category_code?: string | null
  category_name?: string | null
  remark?: string | null
  created_by?: string | null
  created_at: string
}

export const listInterferenceLinks = (params?: { keyword?: string; category_code?: string; created_by?: string; imported_at?: string; page?: number; page_size?: number }) =>
  api.get<{ total: number; page: number; page_size: number; items: InterferenceLinkItem[] }>(
    '/rules/interference-links', { params }
  )

export const importInterferenceLinks = (formData: FormData) =>
  api.post<{ imported: number; skipped: number; errors: string[] }>(
    '/rules/interference-links/import', formData,
    { headers: { 'Content-Type': 'multipart/form-data' } }
  )

export const deleteInterferenceLink = (id: number) =>
  api.delete(`/rules/interference-links/${id}`)

export const deleteSelectedInterferenceLinks = (ids: readonly number[]) =>
  api.post<{ deleted: number }>('/rules/interference-links/delete-selected', { ids })

export const getInterferenceLinkCategoryCount = (category_code: string) =>
  api.get<{ category_code: string; count: number }>('/rules/interference-links/category-count', { params: { category_code } })

export const bulkDeleteInterferenceLinks = (category_code: string) =>
  api.post<{ category_code: string; deleted: number }>('/rules/interference-links/bulk-delete', { category_code })

export const downloadInterferenceLinkTemplate = () =>
  api.get('/rules/interference-links/template', { responseType: 'blob' })

// ─── Dispatch ──────────────────────────────────────────────
export interface DispatchCategoryPlatformStat {
  platform: string | null
  count: number
}

export interface DispatchCategoryStat {
  category_code: string
  category_name: string | null
  count: number
  platforms?: DispatchCategoryPlatformStat[]
}

export interface DispatchRuleStat {
  rule_id: number
  category_code: string | null
  category_name: string | null
  field: string | null
  match_type: string | null
  value: string | null
  item_name_keyword: string | null
  platform: string | null
  priority: number | null
  is_active: number | null
  count: number
  assigned_count?: number
}

export interface DispatchBatchStatsResponse {
  batch_id: number
  total_rows: number | null
  dispatched_rows: number | null
  unmatched_rows: number | null
  other_category_rows?: number
  categories: DispatchCategoryStat[]
  rules: DispatchRuleStat[]
}

export interface DispatchUnmatchedRow {
  id: number
  item_id: string | null
  item_name: string | null
  platform: string | null
  month: number | null
  category_lv1: string | null
  category_lv2: string | null
  category_lv3: string | null
  brand_raw: string | null
  shop_name: string | null
  price: number | null
  price_raw?: string | null
  sales_qty: number | null
  sales_amount: number | null
}

export interface DispatchUnmatchedResponse {
  total: number
  page: number
  page_size: number
  items: DispatchUnmatchedRow[]
}

export const runDispatch = (fileId: number, categoryCode?: string) =>
  api.post('/dispatch/run', categoryCode ? { file_id: fileId, category_code: categoryCode } : { file_id: fileId })

export const runDispatchBatch = (batchKey: string, categoryCode?: string) =>
  api.post('/dispatch/run', categoryCode ? { batch_key: batchKey, category_code: categoryCode } : { batch_key: batchKey })

export const enqueueDispatchCategoryForClean = (batchId: number, categoryCode: string) =>
  api.post<{
    dispatch_batch_id: number
    category_code: string
    dispatch_count: number
    pending_count: number
    queued_count: number
  }>(`/dispatch/batches/${batchId}/categories/${categoryCode}/enqueue-clean`)

export const listDispatchBatches = (params?: Record<string, unknown>) =>
  api.get('/dispatch/batches', { params })

export const getDispatchBatchStats = (batchId: number) =>
  api.get<DispatchBatchStatsResponse>(`/dispatch/batches/${batchId}/stats`)

export const listDispatchUnmatched = (batchId: number, params?: { page?: number; page_size?: number; keyword?: string }) =>
  api.get<DispatchUnmatchedResponse>(`/dispatch/batches/${batchId}/unmatched`, { params })

export interface DispatchExportJob {
  period_type?: 'month' | 'week'
  weeks?: number[]
  job_id: number
  status: 'pending' | 'running' | 'done' | 'error'
  progress: number
  category_code: string | null
  platform: string | null
  month: number | null
  months: number[]
  filename: string | null
  download_url: string | null
  error_msg: string | null
  created_at: string | null
  finished_at: string | null
  downloaders: string[]
  last_download_at: string | null
}

export interface DispatchExportJobsResponse {
  total: number
  items: DispatchExportJob[]
}

export const createDispatchExportJob = (params: { category_code?: string; platform?: string | null; month?: number; months?: number[]; period_type?: 'month' | 'week'; weeks?: number[] }) =>
  api.post('/dispatch/export', {
    period_type: params.period_type ?? 'month',
    weeks: params.weeks ?? [],
    ...(params.category_code ? { category_code: params.category_code } : {}),
    ...(params.platform ? { platform: params.platform } : {}),
    ...(params.months && params.months.length > 0 ? { months: params.months } : {}),
    ...(params.month && (!params.months || params.months.length === 0) ? { month: params.month } : {}),
  })

export const listDispatchExportJobs = (params?: { page?: number; page_size?: number }) =>
  api.get<DispatchExportJobsResponse>('/dispatch/export/jobs', { params })

export const getDispatchExportJob = (jobId: number) =>
  api.get<DispatchExportJob>(`/dispatch/export/jobs/${jobId}`)

export const downloadDispatchExport = (token: string) =>
  api.get(`/dispatch/export/download/${token}`, { responseType: 'blob' })

export const deleteDispatchExportJob = (jobId: number) =>
  api.delete(`/dispatch/export/jobs/${jobId}`)

export interface DispatchRuleCoverageRow {
  week_of_month?: number
  month: number
  category_code: string
  category_name: string | null
  platform: string | null
  rule_id: number
  field: string
  match_type: string
  value: string
  item_name_keyword: string | null
  priority: number
  is_active: number
  assigned_count: number
  is_empty: boolean
  previous_month_counts: { month: number; assigned_count: number | null }[]
}

export interface DispatchMonthlySummary {
  month: number
  is_selected: boolean
  has_source: boolean
  assigned_count: number
  sales_qty: number
  previous_month: number
  has_previous_source: boolean
  previous_assigned_count: number | null
  previous_sales_qty: number | null
  count_change_ratio: number | null
  sales_change_ratio: number | null
  count_large_change: boolean
  sales_large_change: boolean
}

export interface DispatchRuleCoverageResponse {
  rows: DispatchRuleCoverageRow[]
  monthly_summary: DispatchMonthlySummary[]
  change_threshold: number
  total: number
  empty_count: number
  empty_rule_count: number
  months: number[]
  platforms: string[]
}

export const getDispatchRuleCoverage = (params: {
  period_type?: 'month' | 'week'
  weeks?: number[]
  months: number[]
  category_codes?: string[]
  platforms?: string[]
}) => api.get<DispatchRuleCoverageResponse>('/dispatch/rule-coverage', {
  params,
  paramsSerializer: { indexes: null },
})

export const listDispatchRules = (params?: Record<string, unknown>) =>
  api.get('/dispatch/rules', { params })

export const createDispatchRule = (data: unknown) =>
  api.post('/dispatch/rules', data)

export const updateDispatchRule = (id: number, data: unknown) =>
  api.put(`/dispatch/rules/${id}`, data)

export const deleteDispatchRule = (id: number) =>
  api.delete(`/dispatch/rules/${id}`)

// ─── Dispatch: 批量补分发 ────────────────────────────────────
export interface DispatchRedispatchItem {
  id: number
  batch_id: number
  file_id: number | null
  filename: string | null
  status: 'pending' | 'running' | 'done' | 'error' | 'skipped'
  new_batch_id: number | null
  category_count: number | null
  dispatched_rows: number | null
  unmatched_rows: number | null
  error_msg: string | null
  finished_at: string | null
}

export interface DispatchRedispatchJob {
  id: number
  category_code: string
  category_name: string | null
  skip_contained: number
  status: 'pending' | 'running' | 'done' | 'error'
  total_batches: number
  done_batches: number
  success_batches: number
  failed_batches: number
  skipped_batches: number
  error_msg: string | null
  created_by: string | null
  created_at: string | null
  finished_at: string | null
  items?: DispatchRedispatchItem[]
}

export interface DispatchRedispatchJobsResponse {
  total: number
  items: DispatchRedispatchJob[]
}

export const createDispatchRedispatchJob = (params: { batch_ids: number[]; category_code: string; skip_contained?: boolean }) =>
  api.post<{ job_id: number; status: string }>('/dispatch/redispatch', {
    batch_ids: params.batch_ids,
    category_code: params.category_code,
    skip_contained: params.skip_contained ?? false,
  })

export const listDispatchRedispatchJobs = (params?: { page?: number; page_size?: number }) =>
  api.get<DispatchRedispatchJobsResponse>('/dispatch/redispatch/jobs', { params })

export const getDispatchRedispatchJob = (jobId: number) =>
  api.get<DispatchRedispatchJob>(`/dispatch/redispatch/jobs/${jobId}`)

// ─── Export ────────────────────────────────────────────────
export type TriggerExportPayload =
  | { clean_job_id: number; filename_prefix: string }
  | { months: number[]; category_code: string; platforms: string[]; filename_prefix: string; period_type?: 'month' | 'week'; weeks?: number[] }

export interface ExportJobItem {
  category_name?: string | null
  downloaders?: string[]
  period_type?: 'month' | 'week'
  weeks?: number[]
  id: number
  clean_job_id: number | null
  months: number[] | null
  category_code: string | null
  platforms: string[] | null
  filename_prefix: string
  status: 'pending' | 'running' | 'done' | 'error'
  filename: string | null
  token: string | null
  rows: number | null
  pending_rows: number | null
  error_msg: string | null
  created_at: string
}

export interface ExportFilterOption {
  months: number[]
  platforms: string[]
  categories: { code: string; name: string }[]
}

export const triggerExport = (payload: TriggerExportPayload) => api.post('/export', payload)

export const listExportJobs = (clean_job_id?: number) =>
  api.get<{ data: ExportJobItem[] }>('/export/jobs', { params: clean_job_id != null ? { clean_job_id } : {} })

export const getExportJob = (job_id: number) =>
  api.get<ExportJobItem>(`/export/jobs/${job_id}`)

export const getExportFilters = () =>
  api.get<ExportFilterOption>('/export/filters')

export async function downloadExport(token: string, filename: string | null) {
  const { data } = await api.get<Blob>(`/export/download/${encodeURIComponent(token)}`, { responseType: 'blob' })
  const url = URL.createObjectURL(data)
  const link = document.createElement('a')
  link.href = url
  link.download = filename || '已处理数据.xlsx'
  link.click()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

// ─── Metadata ──────────────────────────────────────────────
export const importMetadata = (formData: FormData) =>
  api.post('/metadata/import', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
export const previewMetadata = (formData: FormData) =>
  api.post('/metadata/preview', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
export const listMetadata = (params: Record<string, unknown>) => api.get('/metadata', { params })

export type MetadataSpecPayload = {
  sort_order?: number
  category_code: string
  spec_name: string
  spec_type: string
  spec_values?: string | null
  required?: boolean
  decimal_places?: number | null
  single_select?: boolean
}

export const createMetadata = (data: MetadataSpecPayload) => api.post('/metadata', data)
export const updateMetadata = (id: number, data: unknown) => api.put(`/metadata/${id}`, data)
export const deleteMetadata = (id: number) => api.delete(`/metadata/${id}`)
export const downloadMetadataTemplate = () =>
  api.get('/metadata/template', { responseType: 'blob' })

export type ModelSpecPayload = {
  spec_name: string
  spec_value?: string | null
}

export type ModelItem = {
  id: number
  brand_code: string
  model_code: string | null
  category_code?: string | null
  category_name?: string | null
  attribute_workflow?: boolean
  attributes_complete?: boolean
  missing_required_specs?: string[]
  brand_name?: string | null
  model_name?: string | null
  launch_year?: number | null
  launch_month?: number | null
  launch_week?: number | null
  launch_price?: number | null
  url?: string | null
  series?: string | null
  status: string
  operator?: string | null
  specs: ModelSpecPayload[]
  aliases: { id: number; alias_code: string }[]
  created_at?: string
  updated_at?: string
}

export type CreateModelPayload = {
  brand_code: string
  model_code?: string | null
  category_code?: string | null
  brand_name?: string | null
  model_name?: string | null
  launch_year?: number | null
  launch_month?: number | null
  launch_week?: number | null
  launch_price?: number | null
  url?: string | null
  series?: string | null
  status?: string
  operator?: string | null
  specs?: ModelSpecPayload[]
}

// ─── Models ────────────────────────────────────────────────
export const importModels = (formData: FormData) =>
  api.post('/models/import', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
export const previewModels = (formData: FormData) =>
  api.post('/models/preview', formData, { headers: { 'Content-Type': 'multipart/form-data' } })
export const listModels = (params: Record<string, unknown>) =>
  api.get<PaginatedResponse<ModelItem>>('/models', { params })
export const getModelDetail = (id: number) => api.get<ModelItem>(`/models/${id}`)
export const getCreationSpecSuggestions = (params: {
  category_code: string; spec_name: string; keyword: string; clean_job_id?: number | null
}) => api.get<{ items: string[] }>('/models/spec-suggestions', { params })
export const createModel = (data: CreateModelPayload, cleanJobId?: number | null) =>
  api.post<ModelItem>('/models', data, { params: { clean_job_id: cleanJobId } })
export const updateModel = (id: number, data: CreateModelPayload) => api.put<ModelItem>(`/models/${id}`, data)
export const batchUpdateModelsCategory = (data: { model_ids: number[]; category_code: string }) =>
  api.post<{ updated: number; errors: { model_id: number; reason: string }[] }>('/models/batch-category', data)
export const deleteModel = (id: number) => api.delete(`/models/${id}`)
export const getModelCategoryCount = (category_code: string) =>
  api.get<{ category_code: string; count: number }>('/models/category-count', { params: { category_code } })
export const bulkDeleteModels = (category_code: string) =>
  api.post<{ category_code: string; deleted: number }>('/models/bulk-delete', { category_code })
export const downloadModelTemplate = () =>
  api.get('/models/template', { responseType: 'blob' })

export type ModelExtraField = {
  id: number
  category_code: string
  field_key: string
  field_label: string
  field_type: string
  required: boolean
  sort_order: number
}

export const listModelExtraFields = (params?: { category_code?: string }) =>
  api.get<ModelExtraField[]>('/models/extra-fields', { params })
export const listModelAliases = (modelId: number) =>
  api.get(`/models/${modelId}/aliases`)
export const addModelAlias = (modelId: number, aliasCode: string) =>
  api.post(`/models/${modelId}/aliases`, { alias_code: aliasCode })
export const deleteModelAlias = (modelId: number, aliasId: number) =>
  api.delete(`/models/${modelId}/aliases/${aliasId}`)

// ── 禁用 / 启用 ──────────────────────────────────────────────
export const disableMatch = (matchId: number, reason?: string) =>
  api.patch(`/match/${matchId}/disable`, { reason })

export const enableMatch = (matchId: number) =>
  api.patch(`/match/${matchId}/enable`)

export const avgPriceDisable = (cleanJobId: number, threshold: number) =>
  api.post(`/match/${cleanJobId}/avg-price-disable`, { threshold })

export const listDisabled = (cleanJobId: number, page = 1, pageSize = 20) =>
  api.get(`/match/${cleanJobId}/disabled`, { params: { page, page_size: pageSize } })

// ─── Match ─────────────────────────────────────────────────
export const runMatch = (clean_job_id: number) =>
  api.post('/match/run', { clean_job_id })
export const getMatchProgress = (clean_job_id: number) =>
  api.get(`/match/progress/${clean_job_id}`)
export const getMatchSummary = (clean_job_id: number, params?: Record<string, unknown>) =>
  api.get(`/match/${clean_job_id}/summary`, { params })

export type ModelReviewStatus = 'pending' | 'text_only' | 'disputed' | 'model_pending' | 'attrs_pending' | 'confirmed' | 'ai_confirmed'
export type ModelReviewSelection = { key: number; status: ModelReviewStatus; count?: number }
export type ModelReviewGroup = ModelReviewSelection & {
  item_count: number
  sales_qty: number
  sample_title: string | null
  model: Pick<ModelItem, 'id' | 'brand_code' | 'series' | 'model_code' | 'model_name' | 'attributes_complete' | 'missing_required_specs'> | null
}
export type ModelReviewItemDetail = {
  items: { id: number; item_id: string; item_name: string; item_url: string | null; price: number | null; price_raw?: string | null; sales_qty: number | null }[]
  total: number
  model: ModelReviewGroup['model']
  version: string | null
  specs: Record<string, string | null>
  definitions: Omit<MatchMetadataSpec, 'id'>[]
}
const modelReviewPath = (job: number) => `/match/${job}/model-review`
export const listModelReviewGroups = (job: number, params: Record<string, unknown>) =>
  api.get<{ items: ModelReviewGroup[]; total: number; counts: Record<string, number>; category_code: string }>(modelReviewPath(job), { params })
export const getModelReviewItems = (job: number, selection: ModelReviewSelection, page = 1, keyword = '') =>
  api.get<ModelReviewItemDetail>(`${modelReviewPath(job)}/items`, { params: { ...selection, page, keyword } })
export const getSpecSuggestions = (job: number, model_id: number, spec_name: string, keyword: string) =>
  api.get<{ items: string[] }>(`${modelReviewPath(job)}/spec-suggestions`, { params: { model_id, spec_name, keyword } })
export const assignModelReview = (job: number, groups: ModelReviewSelection[], model_id: number, keyword = '', auto_confirm_complete = false) =>
  api.post<{ updated: number; confirmed: number; model_pending: number }>(`${modelReviewPath(job)}/assign`, { groups, model_id, keyword, auto_confirm_complete })
type ReviewExportScope = { groups: ModelReviewSelection[] }
  | { all_matching: true; expected_count: number; expected_groups: number }
export const exportModelReview = (job: number, scope: ReviewExportScope, keyword = '') =>
  api.post<Blob>(`${modelReviewPath(job)}/export`, { ...scope, keyword }, { responseType: 'blob', timeout: 0 })
export const listModelReviewBatches = (job: number) =>
  api.get<{ id: string; count: number; created_at: string }[]>(`${modelReviewPath(job)}/batches`)
export const approveModelReview = (job: number, batch_id: string) =>
  api.post<{ updated: number; confirmed: number; attrs_pending: number }>(`${modelReviewPath(job)}/approve`, { batch_id })
export const saveModelReviewSpecs = (job: number, payload: {
  groups: ModelReviewSelection[]; model_id: number; version: string; specs: Record<string, string | null>; confirm: boolean; keyword?: string
}) => api.put<{ updated: number; confirmed: number; version: string }>(`${modelReviewPath(job)}/specs`, payload)
export const listPendingMatches = (clean_job_id: number, params?: Record<string, unknown>) =>
  api.get(`/match/${clean_job_id}/pending`, { params })
export const listReviewedMatches = (clean_job_id: number, params?: Record<string, unknown>) =>
  api.get<PaginatedResponse<ReviewedMatchResultOut>>(`/match/${clean_job_id}/reviewed`, { params })
export const updateMatchCoefficient = (match_id: number, coefficient: number | null) =>
  api.patch<ReviewedMatchResultOut>(`/match/${match_id}/coefficient`, { coefficient })
export const updateMatchPrice = (match_id: number, adjusted_price: number | null) =>
  api.patch<ReviewedMatchResultOut>(`/match/${match_id}/price`, { adjusted_price })
export interface AiMatchConfirmation {
  id: number
  outcome: 'ai_confirmed' | 'attrs_pending' | 'uncertain' | 'error'
  model_id?: number
  confidence?: number
  reason: string
}
export const confirmMatchByModel = (matchId: number) =>
  api.post<AiMatchConfirmation>(`/match/ai/confirm/${matchId}`)

export const confirmMatch = (
  match_id: number,
  data: { model_id?: number; excluded?: boolean; ignored?: boolean; disputed?: boolean; reason?: string }
) => api.put(`/match/confirm/${match_id}`, data)

export type BatchIgnoreFilter = BatchConfirmFilter

export type BatchIgnorePayload =
  | { mode: 'ids'; ids: number[] }
  | { mode: 'filter'; filter: BatchIgnoreFilter }

export type BatchIgnoreResult = {
  total: number
  ignored?: number
  success?: number
  failed: number
  truncated?: boolean
  matched_total?: number
  failures?: BatchConfirmFailure[]
}

export const batchIgnoreMatches = (clean_job_id: number, payload: BatchIgnorePayload) =>
  api.post<BatchIgnoreResult>(`/match/${clean_job_id}/batch-ignore`, payload)

export type BatchExcludeResult = {
  total: number
  excluded?: number
  success?: number
  failed: number
  truncated?: boolean
  matched_total?: number
  failures?: BatchConfirmFailure[]
}

export const batchExcludeMatches = (clean_job_id: number, payload: BatchIgnorePayload) =>
  api.post<BatchExcludeResult>(`/match/${clean_job_id}/batch-exclude`, payload)

export type BatchRestoreFilter = Omit<BatchIgnoreFilter, 'tab'> & { tab: 'ignored' }

export type BatchRestorePayload =
  | { mode: 'ids'; ids: number[] }
  | { mode: 'filter'; filter: BatchRestoreFilter }

export type BatchRestoreResult = {
  total: number
  restored?: number
  success?: number
  failed: number
  truncated?: boolean
  matched_total?: number
  failures?: BatchConfirmFailure[]
}

export const batchRestoreMatches = (clean_job_id: number, payload: BatchRestorePayload) =>
  api.post<BatchRestoreResult>(`/match/${clean_job_id}/batch-restore`, payload)

export type BatchConfirmFilter = {
  tab: 'text_only' | 'pending'
  search_filters?: string
  white_label?: number
  price_min?: number | null
  price_max?: number | null
  sales_min?: number | null
  sales_max?: number | null
  keyword?: string | null
  search_by?: 'item_name' | 'item_id' | 'brand_raw' | 'brand_code' | 'shop_name' | 'model_code' | 'series'
  category_name?: string | null
  sort_by?: 'default' | 'item_name_asc' | 'item_name_desc' | 'sales_qty_desc' | 'sales_qty_asc' | 'sales_amount_desc' | 'sales_amount_asc' | 'price_desc' | 'price_asc' | 'updated_at_desc' | 'updated_at_asc'
  top_brands?: number | null
}

export type BatchConfirmPayload =
  | { mode: 'ids'; ids: number[]; model_id: number }
  | { mode: 'filter'; filter: BatchConfirmFilter; model_id: number }

export type BatchConfirmFailure = {
  id: number
  item_name: string | null
  reason: string
}

export type BatchConfirmResult = {
  model_pending?: number
  total: number
  matched_total: number
  truncated: boolean
  success: number
  failed: number
  failures: BatchConfirmFailure[]
}

export type BatchConfirmPreview = {
  total_valid: number
  total_invalid: number
  candidate_distribution: { brand_code: string; model_code: string; model_name?: string | null; series: string | null; count: number }[]
}

export const batchConfirmMatch = (clean_job_id: number, payload: BatchConfirmPayload) =>
  api.post<BatchConfirmResult>(`/match/${clean_job_id}/batch-confirm`, payload)

export const classifyWhiteLabel = (
  clean_job_id: number,
  payload: {
    mode: 'ids' | 'filter'
    ids?: number[]
    filter?: BatchConfirmFilter | Record<string, unknown>
    model_id: number
  },
) => api.post<{ success: number; failed: number; failures: { id: number; reason: string }[] }>(
  `/match/${clean_job_id}/white-label-classify`, payload,
)

export const previewBatchConfirmMatch = (clean_job_id: number, filter: BatchConfirmFilter) =>
  api.get<BatchConfirmPreview>(`/match/${clean_job_id}/batch-confirm/preview`, { params: filter })

export type InvalidModelReassignResult = {
  success: number
  failed: number
  failures: BatchConfirmFailure[]
}

export const reassignInvalidModel = (clean_job_id: number, model_id: number) =>
  api.post<InvalidModelReassignResult>(`/match/${clean_job_id}/invalid-model/reassign`, { model_id })

export interface TransferNoticeOut {
  clean_job_id: number
  new_count: number
  latest_transfer_at: string | null
  checked_at: string
}

export const getTransferNotice = (cleanJobId: number, since: string) =>
  api.get<TransferNoticeOut>(`/match/${cleanJobId}/transfer-notice`, { params: { since } })

export const revertMatch = (match_id: number) =>
  api.post<MatchResultOut>(`/match/items/${match_id}/revert`)

export interface CleanTaskSearchItem {
  id: number
  task_name: string | null
  category_code: string | null
  category_name: string | null
  platform: string | null
  month: number | null
  status: string
  display_name: string | null
}

export const searchCleanTasks = (params: {
  keyword?: string
  exclude_id?: number
  category_code?: string
  platform?: string
  month?: number
  limit?: number
}) =>
  api.get<CleanTaskSearchItem[]>('/clean/tasks/search', { params })

export const transferMatchItem = (match_id: number, target_clean_job_id: number) =>
  api.post<MatchResultOut>(`/match/items/${match_id}/transfer`, { target_clean_job_id })

export const getMatchReviewDetail = (match_id: number) =>
  api.get<MatchReviewDetail>(`/match/items/${match_id}/review-detail`)

export const updateMatchCustomField = (matchId: number, fieldKey: string, value: string | null) =>
  api.patch<{ id: number; custom_fields: MatchCustomField[] }>(
    `/match/items/${matchId}/custom-fields/${encodeURIComponent(fieldKey)}`,
    { value },
  )

export const previewSameTitleMatches = (matchId: number) =>
  api.get<SameTitlePreview>(`/match/items/${matchId}/same-title-preview`)

export const confirmSameTitleMatches = (matchId: number, payload: { model_id: number; include_statuses?: string[] }) =>
  api.post<SameTitleBatchResult>(`/match/items/${matchId}/same-title-confirm`, payload)

export const excludeSameTitleMatches = (matchId: number, payload: { reason?: string; include_statuses?: string[] }) =>
  api.post<SameTitleBatchResult>(`/match/items/${matchId}/same-title-exclude`, payload)

// ─── Analytics Dashboard ─────────────────────────────────────
export type AnalyticsGroupBy = 'model' | 'brand' | 'category' | 'platform'

export interface AnalyticsSummaryParams {
  year?: number
  month?: number
  brand?: string
  category?: string
  platform?: string
  model_keyword?: string
  item_keyword?: string
  group_by?: AnalyticsGroupBy
  page?: number
  page_size?: number
  sort_by?: string
}

export interface AnalyticsMetricRow {
  sales_qty: number
  corrected_sales_qty: number
  sales_amount: number
  avg_price: number | null
  record_count: number
}

export interface AnalyticsSummaryRow extends AnalyticsMetricRow {
  dimension_key: string
  dimension_name: string
  group_by: AnalyticsGroupBy
}

export interface AnalyticsSummaryResponse {
  totals: AnalyticsMetricRow
  rows: AnalyticsSummaryRow[]
  total: number
  page: number
  page_size: number
}

export interface AnalyticsFiltersResponse {
  years: number[]
  months: number[]
  platforms: string[]
  brands: { brand_code: string; brand_name: string | null }[]
  categories: { category_name: string }[]
}

export interface AnalyticsExportResponse {
  job_id: number
  status: 'pending' | 'running' | 'done' | 'error'
  download_url: string
}

export const getAnalyticsFilters = () =>
  api.get<AnalyticsFiltersResponse>('/analytics/filters')

export const getAnalyticsSummary = (params: AnalyticsSummaryParams) =>
  api.get<AnalyticsSummaryResponse>('/analytics/summary', { params })

export const exportAnalyticsSummary = (params: AnalyticsSummaryParams) =>
  api.get<AnalyticsExportResponse>('/analytics/export/summary', { params })

export const exportAnalyticsDetail = (params: AnalyticsSummaryParams & { fields?: string }) =>
  api.get<AnalyticsExportResponse>('/analytics/export/detail', { params })

export const getAnalyticsDownloadUrl = (token: string) => `/api/analytics/download/${token}`

// ─── Workbench ──────────────────────────────────────────────
export const getWorkbenchFilters = (params?: Record<string, unknown>) =>
  api.get('/workbench/filters', { params })
export const queryWorkbenchData = (params: Record<string, unknown>) =>
  api.get('/workbench/data', { params })
export const exportWorkbenchData = (params: Record<string, unknown>) =>
  api.post('/workbench/export', params)
export const getWorkbenchDownloadUrl = (token: string) => `/api/workbench/download/${token}`

export function fetchItemAttrs(publishedItemId: number): Promise<{ attr_name: string; attr_value: string }[]> {
  return api.get<{ attr_name: string; attr_value: string }[]>(`/workbench/item-attrs/${publishedItemId}`).then(r => r.data)
}

export interface WorkbenchExportParams {
  country_code?: string
  period_type?: 'month' | 'week'
  week?: number
  year?: number
  month?: number
  category_name?: string
  platform?: string
  brand_code?: string
  model_code?: string
  series?: string
  item_url?: string
  keyword?: string
  statuses?: string[]
  quarter?: number
}

export function exportWorkbench(params: WorkbenchExportParams) {
  return api.post('/workbench/export', params)
}
export const getWorkbenchExportJob = (jobId: number) =>
  api.get<{
    job_id: number
    status: 'pending' | 'running' | 'done' | 'error'
    progress: number
    download_url: string | null
    error_msg: string | null
  }>(`/workbench/export/jobs/${jobId}`)
export const runPublish = (clean_job_id: number) =>
  api.post('/publish/run', { clean_job_id })
export const listPublishJobs = (clean_job_id?: number) =>
  api.get('/publish/jobs', { params: clean_job_id != null ? { clean_job_id } : {} })

// ─── URL Mappings ───────────────────────────────────────────
export const importUrlMappings = (formData: FormData) =>
  api.post('/url-mappings/import', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const listUrlMappings = (params: Record<string, unknown>) =>
  api.get('/url-mappings', { params })

type UrlMappingInput = { platform: string; item_id: string; model_id: number; price?: number; data_year?: number; data_month?: number }

export const createUrlMapping = (data: UrlMappingInput) =>
  api.post('/url-mappings', data)

export const updateUrlMapping = (id: number, data: UrlMappingInput) =>
  api.put(`/url-mappings/${id}`, data)

export const deleteUrlMapping = (id: number) =>
  api.delete(`/url-mappings/${id}`)

export type UrlMappingFilters = {
  category_code: string
  platform?: string
  brand?: string
  keyword?: string
  year?: number
  month?: number
  start_month?: number
  end_month?: number
  processing_month?: number
  enabled?: boolean
}

export type UrlMappingDeleteScope = UrlMappingFilters & {
  include_ids?: readonly number[]
  exclude_ids?: readonly number[]
}

export const getUrlMappingCategoryCount = (filters: UrlMappingDeleteScope) =>
  api.get<{ category_code: string; count: number }>('/url-mappings/category-count', {
    params: filters,
    paramsSerializer: { indexes: null },
  })

export const bulkDeleteUrlMappings = (filters: UrlMappingDeleteScope, expected_count: number) =>
  api.post<{ category_code: string; deleted: number }>('/url-mappings/bulk-delete', { ...filters, expected_count })

export const bulkSetUrlMappingsEnabled = (filters: UrlMappingDeleteScope, is_enabled: boolean | null) =>
  api.post<{ matched: number; updated: number; is_enabled: boolean | null }>('/url-mappings/bulk-status', { ...filters, is_enabled })

export const downloadUrlMappingTemplate = () =>
  api.get('/url-mappings/template', { responseType: 'blob' })

// ─── Rules - Noise Words ────────────────────────────────────
export const listNoiseWords = (params?: { category_code?: string }) =>
  api.get('/rules/noise-words', { params })

export const createNoiseWord = (payload: { keyword: string; match_field: string; category_code?: string | null }) =>
  api.post('/rules/noise-words', payload)

export const toggleNoiseWord = (id: number) =>
  api.patch(`/rules/noise-words/${id}`)

export const deleteNoiseWord = (id: number) =>
  api.delete(`/rules/noise-words/${id}`)

// ─── Rules - Brand Aliases ──────────────────────────────────
export const listBrandAliases = () =>
  api.get('/rules/brand-aliases')

export const createBrandAlias = (payload: { alias_name: string; brand_code: string }) =>
  api.post('/rules/brand-aliases', payload)

export const importBrandAliases = (formData: FormData) =>
  api.post('/rules/brand-aliases/import', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })

export const deleteBrandAlias = (id: number) =>
  api.delete(`/rules/brand-aliases/${id}`)

// ─── Rules - Match Rules ────────────────────────────────────
export const listMatchRules = () =>
  api.get('/rules/match-rules')

export const createMatchRule = (payload: {
  keyword: string; match_type: string; model_id: number; priority: number
}) => api.post('/rules/match-rules', payload)

export const updateMatchRule = (id: number, payload: Record<string, unknown>) =>
  api.patch(`/rules/match-rules/${id}`, payload)

export const deleteMatchRule = (id: number) =>
  api.delete(`/rules/match-rules/${id}`)

// ─── Rules - Filtered Items ─────────────────────────────────
export type FilteredItemOut = {
  id: number
  raw_data_id: number
  clean_job_id: number
  matched_keyword: string | null
  intervention_rule_id: number | null
  intervention_rule_name: string | null
  matched_reason: string | null
  item_name: string | null
  item_url: string | null
  item_image: string | null
  brand_raw: string | null
  shop_name: string | null
  platform: string | null
  item_id: string | null
  country_code: string | null
  currency_code: string | null
  price: number | null
  price_raw?: string | null
  price_cny: number | null
  sales_qty: number | null
  sales_amount: number | null
  sales_amount_cny: number | null
  created_at: string | null
}

export const listFilteredItems = (params: Record<string, unknown>) =>
  api.get<PaginatedResponse<FilteredItemOut> & { total_sales_qty: number }>('/rules/filtered-items', { params })

export const recoverFilteredItem = (id: number) =>
  api.post<{ recovered: number }>(`/rules/filtered-items/${id}/recover`)

export const recoverFilteredItemsBatch = (ids: number[], clean_job_id?: number) =>
  api.post<{ recovered: number }>('/rules/filtered-items/recover-batch', { ids, clean_job_id })

export const excludeFilteredItem = (id: number) =>
  api.post<{ excluded: number }>(`/rules/filtered-items/${id}/exclude`)

// ─── Rules - Attr Rules ─────────────────────────────────────
export const listAttrRuleCategories = () =>
  api.get('/rules/attr-rules/categories')

export const listAttrRules = (params?: { category_code?: string }) =>
  api.get('/rules/attr-rules', { params })

export const createAttrRule = (payload: {
  keyword: string
  match_type: string
  attr_name: string
  attr_value: string
  category_code?: string | null
  priority: number
}) => api.post('/rules/attr-rules', payload)

export const updateAttrRule = (id: number, payload: Record<string, unknown>) =>
  api.patch(`/rules/attr-rules/${id}`, payload)

export const deleteAttrRule = (id: number) =>
  api.delete(`/rules/attr-rules/${id}`)

export const getAttrRuleCategoryCount = (category_code: string) =>
  api.get<{ category_code: string; count: number }>('/rules/attr-rules/category-count', { params: { category_code } })

export const bulkDeleteAttrRules = (category_code: string) =>
  api.post<{ category_code: string; deleted: number }>('/rules/attr-rules/bulk-delete', { category_code })

export const applyAttrRules = (match_job_id: number) =>
  api.post('/rules/attr-rules/apply', { match_job_id })

// ─── White-label classification ─────────────────────────────
export interface WhiteLabelPolicy {
  category_code: string
  category_name: string
  enabled: boolean
  mode: 'off' | 'suggest' | 'auto'
  brand_code: string
  unmatched_model_id: number | null
}

export interface WhiteLabelModel {
  id: number
  brand_code: string
  model_code: string | null
  model_name: string | null
}

export interface WhiteLabelRule {
  id: number
  category_code: string
  keyword: string
  match_type: 'contains' | 'exact'
  model_id: number
  model_code: string | null
  model_name: string | null
  brand_code: string | null
  priority: number
  is_active: boolean
}

export const listWhiteLabelPolicies = () =>
  api.get<WhiteLabelPolicy[]>('/white-label/policies')

export const upsertWhiteLabelPolicy = (
  category_code: string,
  payload: {
    enabled: boolean
    mode: 'off' | 'suggest' | 'auto'
    brand_code: string
    unmatched_model_id: number | null
  },
) => api.put<WhiteLabelPolicy>(`/white-label/policies/${category_code}`, payload)

export const listWhiteLabelModels = (category_code: string) =>
  api.get<WhiteLabelModel[]>('/white-label/models', { params: { category_code } })

export const listWhiteLabelRules = (category_code: string) =>
  api.get<WhiteLabelRule[]>('/white-label/rules', { params: { category_code } })

export const createWhiteLabelRule = (payload: {
  category_code: string
  keyword: string
  match_type: 'contains' | 'exact'
  model_id: number
  priority: number
  is_active: boolean
}) => api.post<WhiteLabelRule>('/white-label/rules', payload)

export const updateWhiteLabelRule = (id: number, payload: Record<string, unknown>) =>
  api.patch<WhiteLabelRule>(`/white-label/rules/${id}`, payload)

export const deleteWhiteLabelRule = (id: number) =>
  api.delete(`/white-label/rules/${id}`)

// ─── Match - Missing Attrs ──────────────────────────────────
export const listMissingAttrs = (clean_job_id: number, params?: Record<string, unknown>) =>
  api.get(`/match/${clean_job_id}/missing-attrs`, { params })

// ─── Historical Confirmed Results ─────────────────────────────
export interface HistoricalImportError {
  row: number
  reason: string
  file?: string
}

export interface HistoricalImportResult {
  success: number
  created: number
  updated: number
  errors: HistoricalImportError[]
  import_batch: string
  errors_truncated?: boolean
  files?: string[]
}

export interface HistoricalImportStats {
  total_rows: number
  importable_rows: number
  missing_required_rows: number
  missing_model_rows: number
  auto_create_model_count: number
  sample_rows?: number
  sampled?: boolean
}

export interface HistoricalImportJobFile {
  temp_file_id: string
  sheet_name: string
  mapping: Record<string, string>
  category_code?: string | null
  filename?: string
}

export interface HistoricalImportJobPayload {
  files: HistoricalImportJobFile[]
  import_batch?: string | null
}

export interface HistoricalImportJob {
  job_id: number
  status: 'pending' | 'running' | 'done' | 'error' | 'cancelled'
  progress: number
  stage: string
  stage_label: string
  import_batch: string | null
  filename: string | null
  total_files: number
  processed_files: number
  total_rows: number | null
  processed_rows: number
  success_rows: number
  created_rows: number
  updated_rows: number
  error_rows: number
  error_msg: string | null
  created_at: string | null
  finished_at: string | null
  result?: HistoricalImportResult
}

export interface HistoricalExportJob {
  job_id: number
  status: 'pending' | 'running' | 'done' | 'error'
  progress: number
  import_batch: string | null
  total_rows: number | null
  processed_rows: number
  filename: string | null
  error_msg: string | null
  download_url: string | null
  created_at: string | null
  finished_at: string | null
}

export interface HistoricalImportPreview {
  temp_file_id: string
  filename: string
  sheets: string[]
  sheet_name: string
  columns: string[]
  standard_fields: Record<string, string>
  mapping: Record<string, string>
  category_code: string | null
  issues: string[]
  total_rows: number
  stats: HistoricalImportStats
  preview: Record<string, string | null>[]
}

export interface HistoricalConfirmPayload {
  temp_file_id: string
  sheet_name: string
  mapping: Record<string, string>
  category_code?: string | null
}

export interface HistoricalBatchItem {
  batch: string
  count: number
  updated_at: string | null
}

export interface HistoricalMappingItem {
  id: number
  platform: string
  item_id: string | null
  item_url: string | null
  item_name: string
  brand_raw: string | null
  brand_code_raw: string | null
  model_text: string | null
  model_type: string | null
  model_id: number | null
  model_code: string | null
  standard_model_name: string | null
  category_code: string | null
  category_name_raw: string | null
  year: number
  month_num: number
  month: string
  week: string | null
  sales_qty: number | null
  price: number | null
  price_raw?: string | null
  sales_amount: number | null
  import_batch: string | null
  match_key_type: string
  updated_at: string | null
}

export interface HistoricalMappingParams {
  platform?: string
  import_batch?: string
  category_code?: string
  model_keyword?: string
  item_keyword?: string
  month?: string
  page?: number
  page_size?: number
}

export const importHistoricalMappings = (formData: FormData) =>
  api.post<HistoricalImportResult>('/historical/import', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const parseHistoricalImport = (formData: FormData) =>
  api.post<HistoricalImportPreview>('/historical/headers', formData, { headers: { 'Content-Type': 'multipart/form-data' }, timeout: 1800000 })

export const previewHistoricalImport = (payload: HistoricalConfirmPayload) =>
  api.post<HistoricalImportPreview>('/historical/preview', payload)

export const confirmHistoricalImport = (payload: HistoricalConfirmPayload) =>
  api.post<HistoricalImportResult>('/historical/confirm', payload)

export const startHistoricalImportJob = (payload: HistoricalImportJobPayload) =>
  api.post<HistoricalImportJob>('/historical/jobs', payload)

export const getHistoricalImportJob = (jobId: number) =>
  api.get<HistoricalImportJob>(`/historical/jobs/${jobId}`)

export const listHistoricalImportJobs = (limit = 20) =>
  api.get<HistoricalImportJob[]>('/historical/jobs', { params: { limit } })

export const mergeHistoricalBatches = (payload: { batches: string[]; target_batch?: string | null }) =>
  api.post<{ import_batch: string; updated: number }>('/historical/mappings/batch/merge', payload)

export const startHistoricalExportJob = (payload: { import_batch?: string | null }) =>
  api.post<HistoricalExportJob>('/historical/export/jobs', payload)

export const getHistoricalExportJob = (jobId: number) =>
  api.get<HistoricalExportJob>(`/historical/export/jobs/${jobId}`)

export const downloadHistoricalExport = (downloadUrl: string) => {
  const match = /^\/api\/historical\/export\/download\/([a-f0-9]{32})$/.exec(downloadUrl)
  if (!match) throw new Error('历史库下载地址无效')
  return api.get<Blob>(`/historical/export/download/${match[1]}`, { responseType: 'blob' })
}

export const listHistoricalBatches = () =>
  api.get<HistoricalBatchItem[]>('/historical/batches')

export const listHistoricalMappings = (params?: HistoricalMappingParams) =>
  api.get<PaginatedResponse<HistoricalMappingItem>>('/historical/mappings', { params })

export const exportHistoricalMappings = (params?: HistoricalMappingParams) =>
  api.get('/historical/export', { params, responseType: 'blob' })

export const downloadHistoricalTemplate = () =>
  api.get('/historical/template', { responseType: 'blob' })

export const deleteHistoricalMapping = (id: number) =>
  api.delete(`/historical/mappings/${id}`)

export const deleteHistoricalBatch = (importBatch: string) =>
  api.delete('/historical/mappings/batch', { data: { import_batch: importBatch } })

// ─── Rules - Correction Rules ───────────────────────────────
export const listCorrectionRules = (params?: Record<string, unknown>) =>
  api.get('/correction-rules', { params })

export const createCorrectionRule = (payload: Record<string, unknown>) =>
  api.post('/correction-rules', payload)

export const updateCorrectionRule = (id: number, payload: Record<string, unknown>) =>
  api.put(`/correction-rules/${id}`, payload)

export const deleteCorrectionRule = (id: number) =>
  api.delete(`/correction-rules/${id}`)

export const getCorrectionRuleCategoryCount = (category_code: string) =>
  api.get<{ category_code: string; count: number }>('/correction-rules/category-count', { params: { category_code } })

export const bulkDeleteCorrectionRules = (category_code: string) =>
  api.post<{ category_code: string; deleted: number }>('/correction-rules/bulk-delete', { category_code })

export const applyCorrectionRules = (cleanJobId: number) =>
  api.post(`/correction-rules/apply/${cleanJobId}`)

// ─── Match Types ────────────────────────────────────────────
export type PriceFlag = 'ok' | 'high' | 'low' | 'no_history'

export interface PaginatedResponse<T> {
  total: number
  page: number
  page_size: number
  items: T[]
}

export interface MatchCandidateOut {
  model_id: number
  model_code: string | null
  model_name: string | null
  brand_code: string | null
  series: string | null
  match_source: string | null
  score: number
  rank: number
}

export type MatchMetadataSpec = {
  id: number
  spec_name: string
  spec_type: string
  spec_values: string | null
  required: boolean
  decimal_places: number | null
  single_select: boolean
}

export type MatchModelSpec = {
  id: number
  spec_name: string
  spec_value: string | null
}

export type MatchAutoAttr = {
  id: number
  attr_name: string
  attr_value: string
  rule_id: number | null
}

export type MatchCustomField = {
  field_key: string
  field_label: string
  field_type: 'enum' | 'text' | 'bool' | 'number'
  options: string[]
  required: boolean
  value: string | null
  source: 'manual' | 'auto' | 'default' | 'none'
}

export type SameTitlePreviewItem = {
  id: number
  raw_data_id: number
  item_name: string | null
  item_url: string | null
  brand_raw: string | null
  match_status: string
  model_id: number | null
  model_code: string | null
  brand_code: string | null
  sales_qty: number | null
  actionable: boolean
}

export type SameTitlePreview = {
  total: number
  actionable_count: number
  status_counts: Record<string, number>
  items: SameTitlePreviewItem[]
}

export type SameTitleBatchResult = {
  model_pending?: number
  affected_count: number
  url_mapping_count?: number
  attr_result?: { matched_attrs: number; items_processed: number }
}

export interface MatchResultOut {
  price_raw?: string | null
  id: number
  clean_job_id: number
  raw_data_id: number
  model_id?: number | null
  match_status: string
  matched_by: string
  match_source?: string | null
  is_disabled?: number
  disable_reason?: string | null
  brand_identified?: number
  price_flag?: PriceFlag | null
  price_ref?: number | null
  price?: number | null
  adjusted_price?: number | null
  sales_coefficient?: number | null
  dispute_reason?: string | null
  review_note?: string | null
  reviewed_at?: string | null
  revertible?: boolean
  item_name?: string | null
  item_id?: string | null
  item_url?: string | null
  brand_raw?: string | null
  brand_std?: string | null
  model_code?: string | null
  brand_code?: string | null
  manual_brand_code?: string | null
  series?: string | null
  attr_count?: number
  candidates?: MatchCandidateOut[]
  sales_qty?: number | null
  corrected_sales_qty?: number | null
  adjusted_sales_qty?: number | null
  category_name?: string | null
  country_code?: string | null
  country_name?: string | null
  currency_code?: string | null
  price_usd?: number | null
  sales_amount_usd?: number | null
  exchange_rate_month?: number | null
  exchange_rate_source?: string | null
  price_cny?: number | null
  ref_price_cny?: number | null
  sales_amount_cny?: number | null
  adjusted_price_cny?: number | null
}

export interface MatchReviewDetail extends MatchResultOut {
  check_errors?: { rule: string; condition: string; field: string; expected: string; actual: string }[]
  task_specs?: Record<string, string> | null
  month?: number | null
  attribute_workflow?: boolean
  attributes_complete?: boolean
  missing_required_specs?: string[]
  category_code?: string | null
  metadata_specs?: MatchMetadataSpec[]
  model_specs?: MatchModelSpec[]
  match_attrs?: MatchAutoAttr[]
  custom_fields?: MatchCustomField[]
  item_image?: string | null
  platform?: string | null
  item_id?: string | null
  shop_name?: string | null
  ref_price?: number | null
  ref_price_cny?: number | null
  price?: number | null
  price_usd?: number | null
  sales_amount_usd?: number | null
  exchange_rate_month?: number | null
  exchange_rate_source?: string | null
  price_cny?: number | null
  sales_amount?: number | null
  sales_amount_cny?: number | null
  adjusted_price_cny?: number | null
  country_code?: string | null
  currency_code?: string | null
  exchange_rate?: number | null
  rates?: Record<string, { currency_code: string; rate_to_cny: number }>
  url_mapping?: {
    id: number
    model_id: number | null
    brand_code: string | null
    source: string | null
  } | null
}

export type ReviewedMatchResultOut = MatchResultOut

// ─── Brands ───────────────────────────────────────────────────────────────────
export type CreateBrandPayload = {
  brand_code: string
  brand_name?: string | null
  alias_name?: string | null
}

export type UpdateBrandPayload = {
  brand_name?: string | null
  alias_name?: string | null
}

export type BrandItem = {
  brand_code: string
  brand_name: string | null
  original_brand_name: string | null
  category_codes: string[]
  model_count: number
  alias_count: number
  brand_alias_name: string | null
}

export type BrandListResponse = {
  total: number
  page: number
  page_size: number
  items: BrandItem[]
}

export type BrandListParams = {
  keyword?: string
  category_code?: string
  page?: number
  page_size?: number
}

export type BrandAliasItem = {
  id: number
  alias_name: string
  brand_code: string
  is_active: number
}

export const listBrands = (params?: BrandListParams) =>
  api.get<BrandListResponse>('/brands', { params })

export const createBrand = (payload: CreateBrandPayload) =>
  api.post<BrandItem>('/brands', payload)

export type ModelBrandChoice = Pick<BrandItem, 'brand_code' | 'brand_name'> & {
  brand_id: number
  category_name: string
  action: 'created' | 'selected' | 'confirm' | 'linked'
}

export const chooseModelBrand = (payload: CreateBrandPayload & {
  category_code: string
  confirm_brand_id?: number
}) => api.post<ModelBrandChoice>('/brands/for-model', payload)

export const updateBrand = (brandCode: string, payload: UpdateBrandPayload) =>
  api.patch<BrandItem>(`/brands/${encodeURIComponent(brandCode)}`, payload)

export const setBrandCategories = (brandCode: string, categoryCodes: string[]) =>
  api.put<BrandItem>(`/brands/${encodeURIComponent(brandCode)}/categories`, { category_codes: categoryCodes })

export const getBrandCategoryCount = (category_code: string) =>
  api.get<{ category_code: string; count: number }>('/brands/category-count', { params: { category_code } })

export const bulkDeleteBrands = (category_code: string) =>
  api.post<{ category_code: string; deleted: number; aliases_deleted: number }>('/brands/bulk-delete', { category_code })

export const listBrandAliasesByCode = (brandCode: string) =>
  api.get<BrandAliasItem[]>(`/brands/${brandCode}/aliases`)

export type CreateBrandAliasPayload = {
  alias_name: string
}

export const createBrandAliasForCode = (brandCode: string, payload: CreateBrandAliasPayload) =>
  api.post<BrandAliasItem>(`/brands/${brandCode}/aliases`, payload)

export const updateBrandAliasForCode = (
  brandCode: string,
  aliasId: number,
  payload: { alias_name: string },
) => api.patch<BrandAliasItem>(`/brands/${encodeURIComponent(brandCode)}/aliases/${aliasId}`, payload)

export const deleteBrandAliasById = (brandCode: string, aliasId: number) =>
  api.delete(`/brands/${brandCode}/aliases/${aliasId}`)

// ─── Categories ─────────────────────────────────────────────
export type CategoryTreeNode = {
  id: number
  code: string
  name: string
  parent_code: string | null
  sort_order: number
  children: CategoryTreeNode[]
}

export const listCategories = () =>
  api.get('/categories')

export const fetchCategories = () =>
  api.get<{ id: number; code: string; name: string }[]>('/categories').then(r => r.data)

export const fetchAllCategories = () =>
  api.get<{ id: number; code: string; name: string }[]>('/categories/all').then(r => r.data)

export const getCategoryTree = () =>
  api.get<CategoryTreeNode[]>('/categories/tree')

export const createCategory = (data: { code: string; name: string; parent_code?: string | null; sort_order?: number }) =>
  api.post('/categories', data)

export const updateCategory = (id: number, data: { name?: string; parent_code?: string | null; sort_order?: number }) =>
  api.put(`/categories/${id}`, data)

export const deleteCategory = (id: number) =>
  api.delete(`/categories/${id}`)

export type CategoryCustomField = {
  id: number
  category_code: string
  field_key: string
  field_label: string
  field_type: 'enum' | 'text' | 'bool' | 'number'
  options: string | null
  default_value: string | null
  auto_keywords: string | null
  auto_value: string | null
  required: boolean
  export: boolean
  sort_order: number
  is_active: boolean
  created_at: string
  updated_at: string
}

export type CategoryCustomFieldPayload = {
  category_code?: string
  field_key?: string
  field_label: string
  field_type: CategoryCustomField['field_type']
  options?: string | null
  default_value?: string | null
  auto_keywords?: string | null
  auto_value?: string | null
  required: boolean
  export: boolean
  sort_order: number
  is_active: boolean
}

export const listCategoryCustomFields = (category_code?: string) =>
  api.get<CategoryCustomField[]>('/categories/custom-fields', { params: { category_code } })

export const createCategoryCustomField = (data: CategoryCustomFieldPayload & { category_code: string; field_key: string }) =>
  api.post<CategoryCustomField>('/categories/custom-fields', data)

export const updateCategoryCustomField = (id: number, data: Partial<CategoryCustomFieldPayload>) =>
  api.patch<CategoryCustomField>(`/categories/custom-fields/${id}`, data)

export const deleteCategoryCustomField = (id: number) =>
  api.delete(`/categories/custom-fields/${id}`)

// ─── Upload Templates ──────────────────────────────────────
export interface UploadFilenameHints {
  month?: number | null
  platform?: string | null
  country_code?: string | null
  country_name?: string | null
  category_code?: string | null
  category_name?: string | null
  month_ambiguous?: boolean
  platform_ambiguous?: boolean
  country_ambiguous?: boolean
  category_ambiguous?: boolean
  warnings?: string[]
}

export const getUploadHeaders = (formData: FormData) =>
  api.post<{
    temp_file_id: string
    filename: string
    columns: string[]
    suggested_template: {
      id: number
      name: string
      platform: string | null
      mapping: Record<string, string>
      ignore_columns: string[]
    } | null
    match_score: number
    filename_hints?: UploadFilenameHints
  }>('/upload/headers', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export interface UploadValidationPayload {
  period_type?: 'month' | 'week'
  week?: number | string
  weeks?: number[]
  temp_file_id: string
  mapping: Record<string, string>
  ignore_columns: string[]
}

export interface UploadValidationReport {
  filename: string
  total_rows: number
  affected_rows: number
  issue_count: number
  counts: { missing_required: number; invalid_number: number; invalid_month: number }
  samples: Array<{ row: number; field: string; column: string | null; value: string | null; message: string }>
  truncated: boolean
}

export const validateUpload = (payload: UploadValidationPayload) =>
  api.post<UploadValidationReport>('/upload/validate', payload)

export const confirmUpload = (payload: UploadValidationPayload & {
  quality_reviewed?: boolean
  save_template_name?: string
  template_id?: number
  data_region?: string
  country_code?: string
  batch_key?: string
  data_year?: number
}) => api.post('/upload/confirm', payload, { timeout: 600000 })

export interface UploadConfirmJobResponse extends Record<string, unknown> {
  job_id: number
  file_id: number | null
  filename: string | null
  status: 'pending' | 'running' | 'done' | 'error' | 'cancelled'
  stage: string | null
  stage_label: string | null
  progress: number
  total_rows: number | null
  processed_rows: number | null
  inserted_rows: number | null
  skipped_rows: number | null
  error_msg: string | null
  created_at?: string
  finished_at?: string | null
  platform?: string
  month_range?: string
  row_count?: number
  inserted?: number
  skipped?: number
  preview?: Record<string, unknown>[]
}

export const getUploadConfirmJob = (jobId: number) =>
  api.get<UploadConfirmJobResponse>(`/upload/confirm/jobs/${jobId}`)

export const cancelUploadConfirmJob = (jobId: number) =>
  api.post<UploadConfirmJobResponse>(`/upload/confirm/jobs/${jobId}/cancel`)

export const deleteUploadConfirmJob = (jobId: number) =>
  api.delete(`/upload/confirm/jobs/${jobId}`)

export const listUploadConfirmJobs = (params?: { status?: string; limit?: number }) =>
  api.get<UploadConfirmJobResponse[]>('/upload/confirm/jobs', { params })

export const listUploadTemplates = () =>
  api.get<Array<{
    id: number
    name: string
    platform: string | null
    col_fingerprint: string | null
    mapping: Record<string, string>
    ignore_columns: string[] | null
    is_builtin: number
    updated_at: string | null
  }>>('/upload/templates')

export const createUploadTemplate = (data: {
  name: string
  platform?: string | null
  mapping: Record<string, string>
  ignore_columns: string[]
}) => api.post('/upload/templates', data)

export const updateUploadTemplate = (id: number, data: {
  name: string
  platform?: string | null
  mapping: Record<string, string>
  ignore_columns: string[]
}) => api.put(`/upload/templates/${id}`, data)

export const deleteUploadTemplate = (id: number) =>
  api.delete(`/upload/templates/${id}`)

// ─── P10: Module Import (Headers + Confirm) ────────────────────────────────

export const getAttrRuleHeaders = (formData: FormData) =>
  api.post<{
    temp_file_id: string
    filename: string
    columns: string[]
    suggested_template: {
      id: number
      name: string
      mapping: Record<string, string>
      ignore_columns: string[]
    } | null
    match_score: number
  }>('/rules/attr-rules/headers', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const confirmAttrRuleImport = (payload: {
  temp_file_id: string
  mapping: Record<string, string>
  ignore_columns: string[]
  category_code: string
  save_template_name?: string
}) => api.post<{ inserted: number; skipped: number; errors: string[] }>(
  '/rules/attr-rules/confirm', payload
)

export const getModelHeaders = (formData: FormData) =>
  api.post<{
    temp_file_id: string
    filename: string
    columns: string[]
    suggested_template: {
      id: number
      name: string
      mapping: Record<string, string>
      ignore_columns: string[]
    } | null
    match_score: number
  }>('/models/headers', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const confirmModelImport = (payload: {
  temp_file_id: string
  mapping: Record<string, string>
  ignore_columns: string[]
  category_code: string
  save_template_name?: string
}) => api.post<{
  models_inserted: number
  models_updated: number
  specs_inserted: number
  aliases_inserted: number
  errors: string[]
}>('/models/confirm', payload)

export const getUrlMappingHeaders = (formData: FormData) =>
  api.post<{
    temp_file_id: string
    filename: string
    columns: string[]
    suggested_template: {
      id: number
      name: string
      mapping: Record<string, string>
      ignore_columns: string[]
    } | null
    match_score: number
  }>('/url-mappings/headers', formData, { headers: { 'Content-Type': 'multipart/form-data' } })

export const confirmUrlMappingImport = (payload: {
  temp_file_id: string
  mapping: Record<string, string>
  ignore_columns: string[]
  category_code: string
  save_template_name?: string
  data_year?: number
  data_month?: number
}) => api.post<{ inserted: number; updated: number; duplicates: number; skipped: number; errors: string[] }>(
  '/url-mappings/confirm', payload
)

// —— /match-results 页面用 ——
export type MatchResultsTab = 'all' | 'pending_review' | 'confirmed' | 'ai_confirmed'
export type PriceFlagFilter = 'below' | 'above' | 'normal' | 'none'
export type CoefficientFilter = 'with' | 'without'
export interface MatchResultsQuery {
  page?: number
  page_size?: number
  tab?: MatchResultsTab
  clean_job_id?: number
  month?: number
  match_source?: string[]
  price_flag?: PriceFlagFilter
  keyword?: string
  id_keyword?: string
  platform?: string
  brand_keyword?: string
  model_keyword?: string
  category_code?: string
  series?: string
  coefficient_filter?: CoefficientFilter
}
export type MatchResultsSummary = {
  original_price: number | null
  adjusted_price: number | null
  original_sales_qty: number
  adjusted_sales_qty: number
  original_consumption_amount: number
  adjusted_consumption_amount: number
}

export interface MatchResultsResponse {
  total: number
  page: number
  page_size: number
  items: ReviewedMatchResultOut[]
  counts: { all: number; pending_review: number; confirmed: number; ai_confirmed: number }
  summary: MatchResultsSummary
}
export const listMatchResults = (params: MatchResultsQuery) =>
  api.get<MatchResultsResponse>('/match/reviewed', {
    params,
    paramsSerializer: {
      // match_source 数组按重复键序列化（axios 1.x）：?match_source=a&match_source=b
      indexes: null,
    },
  })
export type BulkCoefficientPayload = Omit<MatchResultsQuery, 'page' | 'page_size'> & {
  target: 'price' | 'sales'
  coefficient: number | null
  exclude_ids?: number[]
}

export const bulkUpdateReviewedCoefficient = (payload: BulkCoefficientPayload) =>
  api.post<{ updated_count: number; skipped_range_count?: number; skipped_sales_limit_count?: number }>('/match/reviewed/bulk-coefficient', payload)

export const exportReviewedMatches = (params: Omit<MatchResultsQuery, 'page' | 'page_size'>) =>
  api.get('/match/reviewed/export', {
    params,
    responseType: 'blob',
    paramsSerializer: { indexes: null },
  })

export const getReviewedBulkUpdateTemplate = () =>
  api.get('/match/reviewed/bulk-update-template', { responseType: 'blob' })

export interface BulkUrlUpdateItem {
  match_result_id: number
  clean_job_id: number
  item_id: string | null
  item_url: string | null
  item_name: string | null
  price: number | null
  price_raw?: string | null
  adjusted_price: number | null
  original_sales_qty: number | null
  base_sales_qty: number | null
  sales_coefficient: number | null
  adjusted_sales_qty: number | null
  upload_row_no: number
}

export interface BulkUrlUpdateResponse {
  rows: number
  matched_urls: number
  updated_count: number
  skipped_rows: number
  errors: string[]
  failed_items: Array<{
    upload_row_no: number
    match_result_id?: number
    item_id: string | null
    item_url: string | null
    item_name: string | null
    clean_job_id?: number
    applied_field?: 'price' | 'sales' | null
    requested_sales_qty: number | string | null
    requested_price: number | string | null
    base_sales_qty: number | null
    calculated_sales_coefficient: number | null
    reason: string
  }>
  failed_items_total: number
  failed_items_truncated: boolean
  warnings: string[]
  updated_items: BulkUrlUpdateItem[]
  updated_items_total: number
  updated_items_truncated: boolean
}

export const bulkUpdateReviewedByUrl = (formData: FormData, clean_job_id?: number) => {
  if (clean_job_id != null) formData.append('clean_job_id', String(clean_job_id))
  return api.post<BulkUrlUpdateResponse>('/match/reviewed/bulk-update-by-url', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export interface BulkUrlUpdatePreviewResponse extends BulkUrlUpdateResponse {
  preview_id: string | null
}

export const previewBulkUpdateReviewedByUrl = (formData: FormData, clean_job_id?: number, month?: number) => {
  if (clean_job_id != null) formData.append('clean_job_id', String(clean_job_id))
  if (month != null) formData.append('month', String(month))
  return api.post<BulkUrlUpdatePreviewResponse>('/match/reviewed/bulk-update-by-url/preview', formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  })
}

export const confirmBulkUpdateReviewedByUrl = (preview_id: string) =>
  api.post<BulkUrlUpdateResponse>('/match/reviewed/bulk-update-by-url/confirm', { preview_id })

export const listMatchSeries = (params?: { category_code?: string }) =>
  api.get<string[]>('/match/series', { params })
