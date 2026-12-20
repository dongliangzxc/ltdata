import { formatCurrencyAmount, rateDescription } from '../../utils/currency'
import { useMemo, useState, useEffect, useRef } from 'react'
import { productPriceText } from '../../utils/productPrice'
import {
  Card, Select, Button, Table, Tag, Space, Typography, Input,
  message, Row, Col, Statistic, Tooltip, Progress, Alert, Popconfirm, InputNumber, Tabs,
  List, Descriptions, Empty, Modal, Checkbox, Switch, Popover, Badge, Segmented,
} from 'antd'
import { AimOutlined, StopOutlined, CloudUploadOutlined, LoadingOutlined, LinkOutlined, DownloadOutlined, PlusOutlined, UndoOutlined, SwapOutlined } from '@ant-design/icons'
import { useRequest } from 'ahooks'
import { useSearchParams, useNavigate } from 'react-router-dom'
import {
  listCleanJobs, runMatch, getMatchProgress, getMatchSummary, listPendingMatches,
  confirmMatch, revertMatch, runPublish, listPublishJobs,
  getMatchReviewDetail,
  enableMatch, avgPriceDisable, listDisabled,
  triggerExport, getExportJob, getDownloadUrl,
  getCleanMonthlyPool, rerunCleanTaskWithCurrentRules,
  listFilteredItems, recoverFilteredItem, recoverFilteredItemsBatch, excludeFilteredItem,
  batchConfirmMatch, previewBatchConfirmMatch, reassignInvalidModel, batchIgnoreMatches, batchExcludeMatches, batchRestoreMatches,
  classifyWhiteLabel, listWhiteLabelModels,
  searchCleanTasks, transferMatchItem, getTransferNotice, fetchAllCategories,
  listExchangeRateOptions, getTranslationStatus, translateTexts,
  updateMatchCustomField,
} from '../../services/api'
import type { CleanJobItem, MatchCandidateOut, MatchReviewDetail, FilteredItemOut, ModelItem, BatchConfirmFilter, BatchConfirmResult, BatchIgnoreFilter, BatchRestoreFilter, CleanTaskSearchItem, UserProfile, ExchangeRateOption, MatchCustomField, WhiteLabelModel } from '../../services/api'
import { useCountryName } from '../../hooks/useCountryName'
import { useCategoryOptions } from '../../hooks/useCategoryOptions'
import ProgressModal from '../../components/ProgressModal'
import AttributeInsightCard from './components/AttributeInsightCard'
import SameTitleBatchActions from './components/SameTitleBatchActions'
import AiConfirmAction from './components/AiConfirmAction'
import HoverZoomImage from '../../components/HoverZoomImage'
import FilteredText from './components/FilteredText'
import InterventionRuleModal from './components/InterventionRuleModal'
import CreateModelModal from '../../components/CreateModelModal'
import ModelReviewPanel from '../ModelReview/ModelReviewPanel'
import { buildTransferFilterState, getDefaultTransferFilters, shouldClearTransferTarget } from './utils/transferFilters'
import type { TransferFilters, TransferSelectOption } from './utils/transferFilters'
import { formatModelLabel } from '../../utils/modelLabel'
import { cleanJobIdFromParam, isModelReviewCategory, modelReviewStatusFromParam, modelReviewUrl, modelSelectionFeedback, reviewTodoCount } from '../../utils/modelReview'
import { buildModelSelectOptions, createModelOptionsLoader } from './utils/modelOptions'
import { createRecentModelSelection } from './utils/recentModel'
import { selectedSales } from './utils/reviewSales'
import { nextReviewPosition } from './utils/reviewPosition'

const { Text } = Typography

const POWER_BANK_CATEGORY = 'power_bank'
const TOP_BRANDS_LIMIT = 40


const formatNumber = (value?: number | null) => (
  value != null ? value.toLocaleString() : '-'
)

const isPlaceholderCode = (value?: string | null) => (
  !value || value === '未知' || value === '未识别品牌'
)

const matchSourceMeta = (source?: string | null) => {
  const map: Record<string, { label: string; color: string }> = {
    s0: { label: 'URL映射命中', color: 'blue' },
    historical: { label: '历史库命中', color: 'purple' },
    's0.5': { label: '规则命中', color: 'cyan' },
    s1: { label: '品牌字段匹配', color: 'green' },
    s2: { label: '标题品牌码匹配', color: 'green' },
    s3: { label: '标题品牌名匹配', color: 'green' },
    s4: { label: '型号码兜底匹配', color: 'orange' },
    white_label: { label: '白牌归类', color: 'gold' },
    manual: { label: '人工确认', color: 'blue' },
    llm: { label: '模型确认', color: 'cyan' },
    exclude_reuse: { label: '沿用历史排除', color: 'default' },
  }
  return source ? map[source] : undefined
}

const renderMatchSource = (source?: string | null) => {
  const entry = matchSourceMeta(source)
  if (!source) return <Tag color="default">未知</Tag>
  return entry ? <Tag color={entry.color}>{entry.label}</Tag> : <Tag>{source}</Tag>
}

const getTopCandidate = (item: PendingItem): MatchCandidateOut | undefined =>
  item.candidates?.slice().sort((a, b) => (a.rank ?? 0) - (b.rank ?? 0))[0]

const candidateDistributionLabel = (
  brand_code: string | null | undefined,
  model_code: string | null | undefined,
  model_name: string | null | undefined,
  series: string | null | undefined,
): string => {
  return formatModelLabel({ brand_code, model_code, model_name, series })
}

const isCandidateValidForBatch = (item: PendingItem): { ok: boolean; reason?: string } => {
  if (item.brand_identified === 0) return { ok: false, reason: '未识别品牌，请先补充品牌写法' }
  return { ok: true }
}


type MatchSummary = {
  clean_job_id: number
  total: number
  url_matched: number
  precise_matched?: number
  matched: number
  text_only: number
  pending: number
  confirmed: number
  ai_confirmed?: number
  excluded: number
  disputed: number
  disabled: number
  unidentified_brand?: number
  invalid_model?: number
  ignored?: number
  total_sales_qty?: number
  model_pending?: number
  attrs_pending?: number
}

type PendingItem = {
  id: number
  raw_data_id: number
  item_name: string
  item_url?: string | null
  brand_raw: string
  model_id?: number | null
  model_code?: string | null
  brand_code?: string | null
  category_name?: string
  attr_count?: number
  match_source?: string
  dispute_reason?: string | null
  review_note?: string | null
  reviewed_at?: string | null
  candidates?: MatchCandidateOut[]
  brand_identified?: number
  sales_qty?: number | null
  country_code?: string | null
  currency_code?: string | null
  price_cny?: number | null
  price_raw?: string | null
  ref_price_cny?: number | null
  sales_amount_usd?: number | null
  price_usd?: number | null
  exchange_rate_month?: number | null
  exchange_rate_source?: string | null
  sales_amount_cny?: number | null
}

type DisabledItem = {
  id: number
  item_name: string
  brand_raw: string
  match_status: string
  disable_reason: string | null
}

type ModelOption = {
  id: number
  brand_code: string
  model_code: string | null
  brand_name: string | null
  model_name: string | null
  series: string | null
  attributes_complete?: boolean
}

const modelOptionFromModel = (model: ModelItem): ModelOption => ({
  id: model.id,
  brand_code: model.brand_code,
  model_code: model.model_code,
  brand_name: model.brand_name ?? null,
  model_name: model.model_name ?? null,
  series: model.series ?? null,
  attributes_complete: model.attributes_complete,
})

type PublishJob = {
  id: number
  clean_job_id: number
  status: string
  published_count: number
  created_at: string
}

type MatchProgress = {
  status: 'idle' | 'running' | 'done' | 'error'
  total: number
  processed: number
  matched: number
  rate: number | null
  eta_seconds: number | null
  error?: string
}

type ReviewTabKey = 'text_only' | 'pending' | 'unidentified_brand' | 'disputed' | 'matched' | 'confirmed' | 'invalid_model' | 'excluded' | 'ignored' | 'filtered' | 'model_pending' | 'attrs_pending' | 'ai_confirmed'

type SearchBy = 'matched_reason' | 'item_id' | 'item_name' | 'brand_raw' | 'brand_code' | 'shop_name' | 'model_code' | 'series'

const searchByLabelMap: Record<SearchBy, string> = {
  matched_reason: '过滤原因',
  item_id: '商品ID',
  item_name: '商品名称',
  brand_raw: '原品牌',
  brand_code: '入库品牌',
  shop_name: '店铺',
  model_code: '型号',
  series: '产品系列',
}

const searchByPlaceholderMap: Record<SearchBy, string> = {
  matched_reason: '搜索过滤原因',
  item_id: '搜索商品ID',
  item_name: '搜索宝贝名称',
  brand_raw: '搜索原品牌',
  brand_code: '搜索入库品牌',
  shop_name: '搜索店铺',
  model_code: '搜索型号',
  series: '搜索产品系列',
}

function readStoredUser(): UserProfile | null {
  if (typeof localStorage === 'undefined') return null
  const raw = localStorage.getItem('auth_user')
  if (!raw) return null
  try {
    return JSON.parse(raw) as UserProfile
  } catch {
    return null
  }
}

export default function MatchPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const navigate = useNavigate()
  const selectedJobId = cleanJobIdFromParam(searchParams.get('job_id'))
  const [modelReviewBusy, setModelReviewBusy] = useState(false)
  const currentUser = readStoredUser()
  const canReadCategories = currentUser?.is_admin === 1 || Boolean(currentUser?.permissions?.includes('data_management'))
  const canUseProducts = currentUser?.is_admin === 1 || Boolean(currentUser?.permissions?.includes('product_management'))
  const [running, setRunning] = useState(false)
  const [matchProgress, setMatchProgress] = useState<MatchProgress | null>(null)
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const transferPollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const transferNoticeJobRef = useRef<number | null>(selectedJobId)
  const transferNoticeSinceRef = useRef<string>('')
  const transferNoticeCheckedAtRef = useRef<string | null>(null)
  const [transferNoticeVisible, setTransferNoticeVisible] = useState(false)
  const [transferNoticeCount, setTransferNoticeCount] = useState(0)
  const [transferNoticeSince, setTransferNoticeSince] = useState<string>('')
  const [transferNoticeCheckedAt, setTransferNoticeCheckedAt] = useState<string | null>(null)
  transferNoticeJobRef.current = selectedJobId
  transferNoticeSinceRef.current = transferNoticeSince
  transferNoticeCheckedAtRef.current = transferNoticeCheckedAt
  const [publishing, setPublishing] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [exportProgress, setExportProgress] = useState(0)
  const [exportError, setExportError] = useState('')
  const [exportProgressVisible, setExportProgressVisible] = useState(false)
  const exportPollRef = useRef<ReturnType<typeof setInterval> | null>(null)
  const [summary, setSummary] = useState<MatchSummary | null>(null)
  const [keyword, setKeyword] = useState('')
  const [inputValue, setInputValue] = useState('')
  const [searchBy, setSearchBy] = useState<SearchBy>('item_name')
  const [categoryName, setCategoryName] = useState<string | undefined>()
  const [sortBy, setSortBy] = useState<string>('default')
  const [priceMin, setPriceMin] = useState<number | null>(null)
  const [priceMax, setPriceMax] = useState<number | null>(null)
  const [salesMin, setSalesMin] = useState<number | null>(null)
  const [salesMax, setSalesMax] = useState<number | null>(null)
  const [topBrandsOnly, setTopBrandsOnly] = useState(false)
  const [whiteLabelOnly, setWhiteLabelOnly] = useState(false)
  const [whiteLabelClassifyOpen, setWhiteLabelClassifyOpen] = useState(false)
  const [whiteLabelClassifyModels, setWhiteLabelClassifyModels] = useState<WhiteLabelModel[]>([])
  const [whiteLabelClassifyModelId, setWhiteLabelClassifyModelId] = useState<number | null>(null)
  const [whiteLabelClassifying, setWhiteLabelClassifying] = useState(false)
  const [displayCurrency, setDisplayCurrency] = useState('original')
  const [showTranslation, setShowTranslation] = useState(() => localStorage.getItem('show_translation') !== '0')
  const [translationEnabled, setTranslationEnabled] = useState(false)
  const [translationMap, setTranslationMap] = useState<Record<string, string>>({})
  const translationInFlight = useRef<Set<string>>(new Set())
  const [page, setPage] = useState(1)
  const [confirmingIds, setConfirmingIds] = useState<Set<number>>(new Set())
  const [recoveringFilteredIds, setRecoveringFilteredIds] = useState<Set<number>>(new Set())
  const [selectedFilteredIds, setSelectedFilteredIds] = useState<Set<number>>(new Set())
  const [reasonInput, setReasonInput] = useState('')
  const [reasonKeyword, setReasonKeyword] = useState('')
  const [filteredActionBusy, setFilteredActionBusy] = useState(false)
  const filteredActionBusyRef = useRef(false)
  const [selectedModels, setSelectedModels] = useState<Record<number, number>>({})
  const [publishJobs, setPublishJobs] = useState<PublishJob[]>([])
  const hasSuccessfulPublish = publishJobs.some(job => job.status === 'done')
  const [disabledItems, setDisabledItems] = useState<DisabledItem[]>([])
  const [disabledTotal, setDisabledTotal] = useState(0)
  const [disabledPage, setDisabledPage] = useState(1)
  const [disabledLoading, setDisabledLoading] = useState(false)
  const [avgPriceThreshold, setAvgPriceThreshold] = useState(200)
  const [activeTab, setActiveTab] = useState<ReviewTabKey>('text_only')
  const filteredSelectionScope = JSON.stringify([selectedJobId, activeTab, keyword, searchBy, sortBy, reasonKeyword])
  const filteredSelectionScopeRef = useRef(filteredSelectionScope)
  filteredSelectionScopeRef.current = filteredSelectionScope
  useEffect(() => { setSelectedFilteredIds(new Set()) }, [filteredSelectionScope])
  const [selectedBatchIds, setSelectedBatchIds] = useState<Set<number>>(new Set())
  const [batchConfirming, setBatchConfirming] = useState(false)
  const [batchIgnoring, setBatchIgnoring] = useState(false)
  const [batchExcluding, setBatchExcluding] = useState(false)
  const [batchRestoring, setBatchRestoring] = useState(false)
  const [batchConfirmIds, setBatchConfirmIds] = useState<number[]>([])
  const [batchAllPages, setBatchAllPages] = useState(false)
  const resetBatchSelection = () => {
    setSelectedBatchIds(new Set())
    setBatchConfirmIds([])
    setBatchAllPages(false)
  }

  useEffect(() => {
    setSummary(null)
    setPage(1)
    setPublishJobs([])
    if (searchBy === 'matched_reason') {
      setSearchBy('item_name')
      setKeyword('')
      setInputValue('')
    }
    setReasonInput('')
    setReasonKeyword('')
    setSelectedReviewId(null)
    setSelectedFilteredId(null)
    setReviewDetail(null)
    setFilteredDetail(null)
    resetBatchSelection()
    setRunning(false)
    setMatchProgress(null)
    if (pollTimerRef.current) { clearInterval(pollTimerRef.current); pollTimerRef.current = null }
  }, [selectedJobId])
  const [selectedReviewId, setSelectedReviewId] = useState<number | null>(null)
  const reviewQueryKey = JSON.stringify([selectedJobId, keyword, searchBy, page, activeTab, categoryName, sortBy, priceMin, priceMax, salesMin, salesMax, topBrandsOnly, whiteLabelOnly])
  const reviewLocationKey = `${reviewQueryKey}:${selectedReviewId}`
  const reviewLocationRef = useRef(reviewLocationKey)
  reviewLocationRef.current = reviewLocationKey
  const completedReviewQueueRef = useRef<string | null>(null)
  const reviewQueueKey = `${selectedJobId}:${activeTab}`
  if (completedReviewQueueRef.current !== reviewQueueKey) completedReviewQueueRef.current = null
  const [reviewNavigation, setReviewNavigation] = useState<{
    queryKey: string; locationKey: string; before: number[]; matchId: number;
    result?: { items: PendingItem[]; total: number }; edge?: 'first' | 'last'
  } | null>(null)
  const [selectedFilteredId, setSelectedFilteredId] = useState<number | null>(null)
  const filteredQueryKey = JSON.stringify({ jobId: selectedJobId, keyword, searchBy, page, activeTab, sortBy, reasonKeyword })
  const filteredLocationKey = `${filteredQueryKey}:${selectedFilteredId}`
  const filteredLocationRef = useRef({ key: filteredLocationKey })
  if (filteredLocationRef.current.key !== filteredLocationKey) filteredLocationRef.current = { key: filteredLocationKey }
  const filteredLocation = filteredLocationRef.current
  const [filteredNavigation, setFilteredNavigation] = useState<{
    queryKey: string; location: { key: string }; before: number[]; itemId: number;
    result?: { items: FilteredItemOut[]; total: number }; edge?: 'first' | 'last'
  } | null>(null)
  const [reviewDetail, setReviewDetail] = useState<MatchReviewDetail | null>(null)
  const [filteredDetail, setFilteredDetail] = useState<FilteredItemOut | null>(null)
  const [reviewDetailLoading, setReviewDetailLoading] = useState(false)
  const [savingCustomField, setSavingCustomField] = useState<string | null>(null)
  const [reviewReason, setReviewReason] = useState('')
  const [disputeTarget, setDisputeTarget] = useState<{ id: number; jobId: number; title: string } | null>(null)
  const [disputeReason, setDisputeReason] = useState('')
  const [disputeSaving, setDisputeSaving] = useState(false)
  const [disputeError, setDisputeError] = useState('')
  const disputeSavingRef = useRef(false)
  useEffect(() => { setDisputeTarget(null) }, [selectedJobId])
  const [interventionModalOpen, setInterventionModalOpen] = useState(false)
  const [rerunningRules, setRerunningRules] = useState(false)
  const { data: jobsData, refresh: refreshJobs, refreshAsync: refreshJobsAsync } = useRequest(() => listCleanJobs().then(r => r.data))
  const { data: rateOptionsData } = useRequest(
    () => listExchangeRateOptions().then(r => r.data),
    { refreshDeps: [] }
  )
  const { data: translationStatus } = useRequest(
    () => getTranslationStatus().then(r => r.data),
    { refreshDeps: [] }
  )
  useEffect(() => {
    setTranslationEnabled(Boolean(translationStatus?.enabled))
  }, [translationStatus?.enabled])
  const requestTranslations = async (texts: Array<string | null | undefined>) => {
    if (!translationEnabled || !showTranslation) return
    const needed = Array.from(new Set(
      texts
        .map(text => (text || '').trim())
        .filter(text => text && !translationMap[text] && !translationInFlight.current.has(text))
    )).slice(0, 50)
    if (needed.length === 0) return
    needed.forEach(text => translationInFlight.current.add(text))
    try {
      const res = await translateTexts(needed)
      const updates: Record<string, string> = {}
      for (const item of res.data.translations ?? []) {
        if (item.translated_text && item.translated_text !== item.source_text) {
          updates[item.source_text] = item.translated_text
        }
      }
      if (Object.keys(updates).length > 0) {
        setTranslationMap(prev => ({ ...prev, ...updates }))
      }
    } catch {
      // 翻译失败时保留原文，不打断复核流程
    } finally {
      needed.forEach(text => translationInFlight.current.delete(text))
    }
  }
  const toggleTranslation = (value: boolean) => {
    setShowTranslation(value)
    localStorage.setItem('show_translation', value ? '1' : '0')
  }
  const translatedName = (name?: string | null, countryCode?: string | null) => {
    if (!translationEnabled || !showTranslation || !name || countryCode === 'CN') return null
    const translated = translationMap[name.trim()]
    if (!translated || translated === name) return null
    return (
      <div style={{ fontSize: 12, color: '#8c8c8c', marginTop: 2, lineHeight: '18px' }}>
        【中文】{translated}
      </div>
    )
  }
  const countryName = useCountryName()
  const rateOptions: ExchangeRateOption[] = rateOptionsData ?? []
  const rateMap = useMemo(
    () => Object.fromEntries(rateOptions.map(option => [option.platform ? `${option.platform}:${option.country_code}` : option.country_code, option])),
    [rateOptions]
  )
  const displayCurrencyOptions = useMemo(() => [
    { value: 'original', label: '原币' },
    { value: 'CNY', label: '人民币（CNY）' },
    { value: 'USD', label: '美元（USD）' },
    ...rateOptions.filter((option, index, all) => option.country_code !== 'CN' && option.country_code !== 'US' && all.findIndex(o => o.country_code === option.country_code) === index).map(option => ({
      value: option.country_code,
      label: `${option.country_name}（${option.currency_code}）`,
    })),
  ], [rateOptions])
  const selectedJob = (jobsData ?? []).find((job: CleanJobItem) => job.id === selectedJobId)
  const canReviewModels = isModelReviewCategory(selectedJob?.category_code || selectedJob?.dispatch_category_code)
  const isModelView = canReviewModels && searchParams.get('view') === 'models'
  const isPowerBankJob = selectedJob?.category_code === POWER_BANK_CATEGORY || selectedJob?.dispatch_category_code === POWER_BANK_CATEGORY
  const fetchSummary = (jobId?: number) => {
    const id = jobId ?? selectedJobId
    if (!id) return Promise.resolve()
    return getMatchSummary(id).then(r => {
      if (transferNoticeJobRef.current === id) setSummary(r.data)
    })
  }

  // 复核队列的筛选条件（与列表一致），用于把统计条数也按搜索/筛选后展示
  const hasSummaryFilter = !!(
    (searchBy !== 'matched_reason' && keyword) || categoryName ||
    priceMin != null || priceMax != null || salesMin != null || salesMax != null ||
    (topBrandsOnly && isPowerBankJob)
  )
  const summaryFilterParams = {
    keyword: searchBy === 'matched_reason' ? undefined : keyword || undefined,
    search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
    category_name: categoryName || undefined,
    price_min: priceMin ?? undefined,
    price_max: priceMax ?? undefined,
    sales_min: salesMin ?? undefined,
    sales_max: salesMax ?? undefined,
    top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : undefined,
  }
  const summaryScope = JSON.stringify([selectedJobId, summaryFilterParams])
  const { data: viewSummary } = useRequest(
    () => getMatchSummary(selectedJobId!, summaryFilterParams).then(r => ({ scope: summaryScope, summary: r.data })),
    {
      ready: selectedJobId != null && summary != null && hasSummaryFilter,
      // 所有处理入口都会更新任务统计；同一入口同时使筛选统计失效，避免遗漏单条、批量或型号操作。
      refreshDeps: [summary, summaryScope, hasSummaryFilter],
    }
  )
  // useRequest 刷新时保留旧 data；任务/条件变化时不能展示另一范围的统计。
  const summaryView = hasSummaryFilter ? (viewSummary?.scope === summaryScope ? viewSummary.summary : null) : summary
  const [modelOptions, setModelOptions] = useState<ModelOption[]>([])
  const [modelSearchLoading, setModelSearchLoading] = useState(false)
  const [modelSearchValue, setModelSearchValue] = useState('')
  const modelSearchSeqRef = useRef(0)
  const [recentModelSelection] = useState(() => createRecentModelSelection())
  const [modelOptionsLoader] = useState(() => createModelOptionsLoader())
  const allModelSelectOptions = useMemo(() => buildModelSelectOptions(modelOptions), [modelOptions])
  const modelSelectOptions = useMemo(() => recentModelSelection.displayOptions(
    allModelSelectOptions, modelSearchValue,
  ), [allModelSelectOptions, modelSearchValue, recentModelSelection])
  const [createModelOpen, setCreateModelOpen] = useState(false)
  const [createModelContext, setCreateModelContext] = useState<'review' | 'batch'>('review')
  const [batchConfirmModalOpen, setBatchConfirmModalOpen] = useState(false)
  const [batchConfirmUseFilterMode, setBatchConfirmUseFilterMode] = useState(false)
  const [batchConfirmFilter, setBatchConfirmFilter] = useState<BatchConfirmFilter | null>(null)
  const [batchConfirmProcessCount, setBatchConfirmProcessCount] = useState(0)
  const [batchConfirmDistributionLines, setBatchConfirmDistributionLines] = useState<string[]>([])
  const [batchConfirmTruncatedNote, setBatchConfirmTruncatedNote] = useState('')
  const [batchModelOptions, setBatchModelOptions] = useState<ModelOption[]>([])
  const [batchModelId, setBatchModelId] = useState<number | null>(null)
  const [batchModelSearchLoading, setBatchModelSearchLoading] = useState(false)
  const batchModelSearchSeqRef = useRef(0)
  const [invalidModelModalOpen, setInvalidModelModalOpen] = useState(false)
  const [invalidModelReassigning, setInvalidModelReassigning] = useState(false)
  const [transferModalOpen, setTransferModalOpen] = useState(false)
  const [transferTargetId, setTransferTargetId] = useState<number | undefined>(undefined)
  const [transferOptions, setTransferOptions] = useState<CleanTaskSearchItem[]>([])
  const [transferSearching, setTransferSearching] = useState(false)
  const [transferSubmitting, setTransferSubmitting] = useState(false)
  const [transferError, setTransferError] = useState<string | null>(null)
  const [transferKeyword, setTransferKeyword] = useState('')
  const [transferCategoryFilter, setTransferCategoryFilter] = useState<string | undefined>(undefined)
  const [transferPlatformFilter, setTransferPlatformFilter] = useState<string | undefined>(undefined)
  const [transferMonthFilter, setTransferMonthFilter] = useState<number | undefined>(undefined)
  const debouncedSearchClean = useRef<number | null>(null)
  const transferSearchSeqRef = useRef(0)
  const { options: fetchedCategoryOptions } = useCategoryOptions(canReadCategories)
  const categoryOptions = useMemo(() => fetchedCategoryOptions.length ? fetchedCategoryOptions
    : Array.from(new Set((jobsData ?? []).map(job => job.category_code || job.dispatch_category_code).filter((code): code is string => Boolean(code))))
      .map(code => ({ value: code, label: code })), [fetchedCategoryOptions, jobsData])
  const [transferCategoryOptionsSource, setTransferCategoryOptionsSource] = useState<TransferSelectOption<string>[]>([])
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter(c => allowed.has(c.value))
  }, [categoryOptions, currentUser])
  const allTransferCategoryOptions = transferCategoryOptionsSource.length
    ? transferCategoryOptionsSource
    : categoryOptions
  const categoryLabelMap = new Map(allTransferCategoryOptions.map(item => [item.value, item.label]))
  const transferOptionSources = {
    categoryOptions: allTransferCategoryOptions,
  }
  const {
    categoryOptions: transferCategoryOptions,
    platformOptions: transferPlatformOptions,
    monthOptions: transferMonthOptions,
  } = buildTransferFilterState(jobsData ?? [], {}, categoryLabelMap, transferOptionSources)
  const { filteredOptions: filteredTransferOptions } = buildTransferFilterState(
    transferOptions,
    {
      category: transferCategoryFilter,
      platform: transferPlatformFilter,
      month: transferMonthFilter,
    },
    categoryLabelMap,
    transferOptionSources
  )

  useEffect(() => {
    if (!canReadCategories) { setTransferCategoryOptionsSource([]); return }
    let active = true
    fetchAllCategories()
      .then(cats => {
        if (!active) return
        setTransferCategoryOptionsSource(cats.map(c => ({ label: c.name, value: c.code })))
      })
      .catch(() => {
        if (!active) return
        setTransferCategoryOptionsSource([])
      })
    return () => { active = false }
  }, [canReadCategories])

  useEffect(() => {
    if (shouldClearTransferTarget(transferTargetId, filteredTransferOptions)) {
      setTransferTargetId(undefined)
    }
  }, [filteredTransferOptions, transferTargetId])

  useEffect(() => {
    if (!transferModalOpen) return
    doSearchCleanTasks(transferKeyword)
  }, [transferCategoryFilter, transferPlatformFilter, transferMonthFilter])
  const preciseMatchedCount = summaryView?.precise_matched ?? summaryView?.url_matched ?? 0
  const otherAutoMatchedCount = summaryView ? Math.max(summaryView.matched - Math.max(preciseMatchedCount - (summaryView.url_matched ?? 0), 0), 0) : 0
  const taskReadyCount = summary ? (summary.url_matched ?? 0) + summary.matched + summary.confirmed + (summary.ai_confirmed ?? 0) : 0
  const readyCount = summaryView ? (summaryView.url_matched ?? 0) + summaryView.matched + summaryView.confirmed + (summaryView.ai_confirmed ?? 0) : 0

  useEffect(() => {
    recentModelSelection.enter(`${selectedJobId ?? ''}:${selectedJob?.category_code || selectedJob?.dispatch_category_code || ''}`)
  }, [selectedJobId, selectedJob?.category_code, selectedJob?.dispatch_category_code, recentModelSelection])

  useEffect(() => {
    modelSearchSeqRef.current += 1
    setModelSearchValue('')
    setModelOptions([])
    setModelSearchLoading(false)
  }, [reviewDetail?.id, reviewDetail?.category_code])

  const handleModelSearch = async () => {
    const searchSeq = ++modelSearchSeqRef.current
    setModelSearchValue('')
    setModelSearchLoading(true)
    try {
      const models = await modelOptionsLoader.load(reviewDetail?.category_code || undefined)
      if (searchSeq !== modelSearchSeqRef.current) return
      setModelOptions(models.map(modelOptionFromModel))
    } catch {
      // handled by interceptor
    } finally {
      if (searchSeq === modelSearchSeqRef.current) setModelSearchLoading(false)
    }
  }

  const batchModelCategory = selectedJob?.category_code || selectedJob?.dispatch_category_code
    || (reviewDetail?.clean_job_id === selectedJobId ? reviewDetail?.category_code : undefined)
  const batchModelSelectOptions = useMemo(() => buildModelSelectOptions(batchModelOptions), [batchModelOptions])

  useEffect(() => {
    batchModelSearchSeqRef.current += 1
    setBatchModelOptions([])
    setBatchModelId(null)
    setBatchModelSearchLoading(false)
  }, [selectedJobId, batchModelCategory, batchConfirmModalOpen, invalidModelModalOpen])

  const handleBatchModelSearch = async () => {
    if (!batchModelCategory) {
      message.info('当前任务品类加载中，请稍后重新展开型号列表')
      return
    }
    const searchSeq = batchModelSearchSeqRef.current + 1
    batchModelSearchSeqRef.current = searchSeq
    setBatchModelSearchLoading(true)
    try {
      const models = await modelOptionsLoader.load(batchModelCategory)
      if (searchSeq !== batchModelSearchSeqRef.current) return
      setBatchModelOptions(models.map(modelOptionFromModel))
    } catch {
      // handled by interceptor; the loader discards failed pages so reopening can retry
    } finally {
      if (searchSeq === batchModelSearchSeqRef.current) setBatchModelSearchLoading(false)
    }
  }

  const closeCreateModelModal = () => {
    setCreateModelOpen(false)
    setCreateModelContext('review')
  }

  const handleCreatedModel = (model: ModelItem) => {
    modelOptionsLoader.invalidate()
    modelSearchSeqRef.current += 1
    setModelSearchLoading(false)
    const option = modelOptionFromModel(model)
    if (createModelContext === 'batch') {
      batchModelSearchSeqRef.current += 1
      setBatchModelSearchLoading(false)
      setBatchModelOptions(prev => {
        const exists = prev.some(item => item.id === model.id)
        return exists ? prev : [option, ...prev]
      })
      setBatchModelId(model.id)
      setCreateModelOpen(false)
      setCreateModelContext('review')
      message.success('型号已创建并选中')
      return
    }

    if (!reviewDetail) return
    setModelOptions(prev => {
      const exists = prev.some(item => item.id === model.id)
      return exists ? prev : [option, ...prev]
    })
    setCreateModelOpen(false)

    const modelLabel = formatModelLabel(model)
    Modal.confirm({
      title: model.attributes_complete === false ? '选用新型号并稍后补属性？' : '选用新创建的型号并完成？',
      content: `新创建的型号 ${modelLabel} 已入库。${model.attributes_complete === false ? '属性尚未完整，选用后进入机型待核对。' : '是否将该记录选用为当前型号并直接处理完成？'}`,
      okText: model.attributes_complete === false ? '保存型号，稍后补属性' : '选用并完成',
      cancelText: '仅选中',
      onOk: async () => {
        const rememberSelection = recentModelSelection.beginSelection(model.id)
        try {
          const result = await confirmMatch(reviewDetail.id, { model_id: model.id })
          rememberSelection()
          message.success(modelSelectionFeedback(result.data.match_status))
          refreshReviewWorkbench(reviewDetail.id)
        } catch {
          // handled by interceptor
        }
      },
      onCancel: () => {
        setSelectedModels(prev => ({ ...prev, [reviewDetail.id]: model.id }))
        message.success('型号已创建并选中')
      },
    })
  }

  const { data: pendingData, loading: pendingLoading, error: pendingError, refresh: refreshPending, refreshAsync: refreshPendingAsync } = useRequest(
    () => listPendingMatches(selectedJobId!, {
      keyword: keyword || undefined,
      search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
      page,
      page_size: 20,
      status: activeTab === 'unidentified_brand' ? 'pending' : activeTab,
      ...(activeTab === 'unidentified_brand' ? { brand_identified: 0 } : {}),
      category_name: categoryName || undefined,
      sort_by: sortBy !== 'default' ? sortBy : undefined,
      price_min: priceMin ?? undefined,
      price_max: priceMax ?? undefined,
      sales_min: salesMin ?? undefined,
      sales_max: salesMax ?? undefined,
      top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : undefined,
      ...(activeTab === 'pending' && whiteLabelOnly ? { white_label: 1 } : {}),
    }).then(r => ({ ...r.data, reviewQueryKey })),
    {
      ready: selectedJobId != null && summary != null && summary.total > 0 && activeTab !== 'filtered',
      refreshDeps: [selectedJobId, keyword, searchBy, page, activeTab, categoryName, sortBy, priceMin, priceMax, salesMin, salesMax, topBrandsOnly, whiteLabelOnly],
    }
  )

  const applyReasonFilter = (value: string) => {
    const next = value.trim()
    setReasonInput(next)
    setReasonKeyword(next)
    setFilteredNavigation(null)
    setPage(1)
    setSelectedFilteredIds(new Set())
    setSelectedFilteredId(null)
    setFilteredDetail(null)
  }

  const { data: filteredData, loading: filteredLoading, error: filteredError, refresh: refreshFiltered, refreshAsync: refreshFilteredAsync } = useRequest(
    () => listFilteredItems({
      clean_job_id: selectedJobId!,
      reason_keyword: activeTab === 'filtered' ? reasonKeyword || undefined : undefined,
      keyword: keyword || undefined,
      search_by: searchBy === 'brand_code' ? 'item_name' : searchBy,
      sort_by: sortBy,
      page,
      page_size: 20,
    }).then(r => ({ ...r.data, filteredQueryKey })),
    {
      ready: selectedJobId != null,
      refreshDeps: [selectedJobId, keyword, searchBy, page, activeTab, sortBy, reasonKeyword],
    }
  )

  // A saved row may have left the current queue. Keep checks on the other pages.
  useEffect(() => {
    if (!reviewNavigation?.result || reviewNavigation.result !== pendingData || batchAllPages ||
        pendingData.reviewQueryKey !== reviewQueryKey) return
    const remaining = new Set(pendingData.items.map((item: PendingItem) => item.id))
    const removed = reviewNavigation.before.filter(id => !remaining.has(id))
    if (removed.length) setSelectedBatchIds(ids => new Set([...ids].filter(id => !removed.includes(id))))
  }, [reviewNavigation, pendingData, batchAllPages, reviewQueryKey])

  const inArchive = activeTab === 'filtered'
  const reviewPage = pendingData?.reviewQueryKey === reviewQueryKey ? pendingData : undefined
  const archivePage = filteredData?.filteredQueryKey === filteredQueryKey ? filteredData : undefined
  const queuePage = inArchive ? archivePage : reviewPage
  const checkedIds = inArchive ? selectedFilteredIds : selectedBatchIds
  const allResults = !inArchive && batchAllPages
  const salesScope = inArchive ? filteredSelectionScope : JSON.stringify([summaryScope, activeTab, whiteLabelOnly, sortBy])
  const previousSales = useRef({ scope: salesScope, quantities: new Map<number, number>() })
  const checkedSales = useMemo(() => selectedSales(
    checkedIds, queuePage?.items ?? [],
    previousSales.current.scope === salesScope ? previousSales.current.quantities : new Map(),
  ), [checkedIds, queuePage, salesScope])
  useEffect(() => {
    previousSales.current = { scope: salesScope, quantities: checkedSales.quantities }
  }, [salesScope, checkedSales])
  const salesCount = allResults ? queuePage?.total : checkedIds.size
  // A failed same-query refresh retains the row position but invalidates its sum.
  const salesLoading = inArchive ? filteredLoading || filteredError : pendingLoading || pendingError
  const salesTotal = !allResults && checkedIds.size ? checkedSales.total : queuePage?.total_sales_qty

  useEffect(() => {
    const texts = (pendingData?.items ?? [])
      .filter((item: PendingItem) => item.country_code !== 'CN')
      .map((item: PendingItem) => item.item_name)
    void requestTranslations(texts)
  }, [translationEnabled, showTranslation, pendingData])

  useEffect(() => {
    const texts = (filteredData?.items ?? [])
      .filter((item: FilteredItemOut) => item.country_code !== 'CN')
      .map((item: FilteredItemOut) => item.item_name)
    void requestTranslations(texts)
  }, [translationEnabled, showTranslation, filteredData])

  useEffect(() => {
    if (reviewDetail?.country_code === 'CN') return
    void requestTranslations([reviewDetail?.item_name])
  }, [translationEnabled, showTranslation, reviewDetail])

  useEffect(() => {
    if (filteredDetail?.country_code === 'CN') return
    void requestTranslations([filteredDetail?.item_name])
  }, [translationEnabled, showTranslation, filteredDetail])

  useEffect(() => {
    if (rerunningRules || activeTab === 'filtered') return
    // A previous page/task response cannot choose a row in the new queue.
    if (pendingData?.reviewQueryKey !== reviewQueryKey) return
    if (reviewNavigation && !reviewNavigation.edge && reviewNavigation.locationKey !== reviewLocationKey) {
      setReviewNavigation(null)
      return
    }
    if (reviewNavigation?.queryKey === reviewQueryKey) {
      if (!reviewNavigation.edge && pendingData !== reviewNavigation.result) return
      const ids = (pendingData.items ?? []).map((item: PendingItem) => item.id)
      const next: ReturnType<typeof nextReviewPosition> = reviewNavigation.edge
        ? { id: (reviewNavigation.edge === 'first' ? ids[0] : ids[ids.length - 1]) ?? null, page }
        : nextReviewPosition(reviewNavigation.before, reviewNavigation.matchId, ids, pendingData.total, page)
      if (next.page !== page) {
        const query = JSON.parse(reviewQueryKey)
        query[3] = next.page
        setReviewNavigation({ ...reviewNavigation, queryKey: JSON.stringify(query), edge: next.edge, result: undefined })
        setPage(next.page)
        return
      }
      setReviewNavigation(null)
      setSelectedReviewId(next.id)
      if (next.id == null) setReviewDetail(null)
      return
    }
    if (reviewNavigation) setReviewNavigation(null)
    const items = pendingData?.items ?? []
    if (items.length === 0) {
      setSelectedReviewId(null)
      setReviewDetail(null)
      return
    }
    if (!selectedReviewId || !items.some((item: PendingItem) => item.id === selectedReviewId)) {
      setSelectedReviewId(items[0].id)
    }
  }, [activeTab, pendingData, selectedReviewId, rerunningRules, reviewQueryKey, reviewLocationKey, reviewNavigation, page])

  useEffect(() => {
    if (selectedReviewId == null) return
    document.querySelector(`[data-review-id="${selectedReviewId}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [selectedReviewId, pendingData])

  useEffect(() => {
    if (rerunningRules || activeTab !== 'filtered') return
    if (filteredData?.filteredQueryKey !== filteredQueryKey) return
    if (filteredNavigation && !filteredNavigation.edge && filteredNavigation.location !== filteredLocation) {
      setFilteredNavigation(null)
      return
    }
    const items = filteredData?.items ?? []
    if (filteredNavigation?.queryKey === filteredQueryKey) {
      if (!filteredNavigation.edge && filteredData !== filteredNavigation.result) return
      const ids = items.map((item: FilteredItemOut) => item.id)
      const next: ReturnType<typeof nextReviewPosition> = filteredNavigation.edge
        ? { id: (filteredNavigation.edge === 'first' ? ids[0] : ids[ids.length - 1]) ?? null, page }
        : nextReviewPosition(filteredNavigation.before, filteredNavigation.itemId, ids, filteredData.total, page)
      if (next.page !== page) {
        setFilteredNavigation({ ...filteredNavigation, queryKey: JSON.stringify({ ...JSON.parse(filteredQueryKey), page: next.page }), edge: next.edge, result: undefined })
        setPage(next.page)
        return
      }
      setFilteredNavigation(null)
      setSelectedFilteredId(next.id)
      setFilteredDetail(items.find((item: FilteredItemOut) => item.id === next.id) ?? null)
      return
    }
    if (filteredNavigation) setFilteredNavigation(null)
    if (!items.length && page > 1) {
      setPage(Math.max(1, Math.ceil((filteredData?.total ?? 0) / 20)))
      return
    }
    const selected = items.find((item: FilteredItemOut) => item.id === selectedFilteredId) ?? items[0] ?? null
    setSelectedFilteredId(selected?.id ?? null)
    setFilteredDetail(selected)
  }, [activeTab, filteredData, selectedFilteredId, rerunningRules, filteredQueryKey, filteredLocation, filteredNavigation, page])

  useEffect(() => {
    if (activeTab !== 'filtered' || selectedFilteredId == null) return
    document.querySelector(`[data-filtered-id="${selectedFilteredId}"]`)?.scrollIntoView({ block: 'nearest' })
  }, [activeTab, selectedFilteredId, filteredData])

  useEffect(() => {
    if (rerunningRules || !selectedReviewId || activeTab === 'filtered') return
    // 快速切换选中项时，先发出的详情请求可能后返回；用 cancelled 丢弃过期响应，
    // 避免右侧详情停留在上一条记录（与左侧选中项不一致）。
    let cancelled = false
    setReviewDetailLoading(true)
    setReviewDetail(null)
    getMatchReviewDetail(selectedReviewId)
      .then(r => {
        if (cancelled) return
        setReviewDetail(r.data)
        setReviewReason(r.data.dispute_reason || r.data.review_note || '')
      })
      .catch((err: any) => {
        if (!cancelled) message.error(err?.response?.data?.detail || '加载复核详情失败')
      })
      .finally(() => {
        if (!cancelled) setReviewDetailLoading(false)
      })
    return () => { cancelled = true }
  }, [activeTab, selectedReviewId, rerunningRules])

  const handleUpdateCustomField = async (field: MatchCustomField, value: string | null) => {
    if (!reviewDetail) return
    if (value === (field.value ?? null)) return
    setSavingCustomField(field.field_key)
    try {
      const res = await updateMatchCustomField(reviewDetail.id, field.field_key, value)
      setReviewDetail(prev => prev ? { ...prev, custom_fields: res.data.custom_fields } : prev)
    } finally {
      setSavingCustomField(null)
    }
  }

  const renderCustomFieldValue = (field: MatchCustomField) => {
    const saving = savingCustomField === field.field_key
    const sourceTag = field.source === 'manual'
      ? <Tag color="blue">人工</Tag>
      : field.source === 'auto'
        ? <Tag color="green">自动</Tag>
        : field.source === 'default'
          ? <Tag>默认</Tag>
          : null
    if (field.field_type === 'enum' || field.field_type === 'bool') {
      const options = field.options.length
        ? field.options
        : ['是', '否']
      return (
        <Space size={4}>
          <Select
            size="small"
            allowClear
            style={{ minWidth: 100 }}
            loading={saving}
            disabled={saving}
            value={field.value ?? undefined}
            options={options.map(option => ({ value: option, label: option }))}
            onChange={value => void handleUpdateCustomField(field, value ?? null)}
          />
          {sourceTag}
        </Space>
      )
    }
    return (
      <Space size={4}>
        <Input
          key={`${field.field_key}-${field.value ?? ''}`}
          size="small"
          style={{ width: 140 }}
          defaultValue={field.value ?? ''}
          disabled={saving}
          onBlur={event => {
            const next = event.target.value.trim()
            void handleUpdateCustomField(field, next || null)
          }}
          onPressEnter={event => {
            const next = event.currentTarget.value.trim()
            void handleUpdateCustomField(field, next || null)
          }}
        />
        {sourceTag}
      </Space>
    )
  }

  // 跨页全选模式下翻新页：新页可选项默认全部勾中（§3.3 "翻页保留"）
  useEffect(() => {
    if (!batchAllPages) return
    if (activeTab === 'filtered' || pendingData?.reviewQueryKey !== reviewQueryKey) return
    const items: PendingItem[] = pendingData.items
    // 忽略不要求候选型号，跨页选择需要覆盖当前页所有记录（包括未识别品牌）。
    setSelectedBatchIds(new Set(items.map(item => item.id)))
  }, [batchAllPages, activeTab, pendingData, reviewQueryKey])

  useEffect(() => {
    if (!summary || rerunningRules || activeTab === 'filtered') return
    // Finishing the last row must show the empty current queue, rather than
    // switch to another status and appear to jump back to its first record.
    if (completedReviewQueueRef.current === reviewQueueKey) return
    const counts: Record<ReviewTabKey, number> = {
      text_only: summary.text_only ?? 0,
      pending: summary.pending ?? 0,
      unidentified_brand: summary.unidentified_brand ?? 0,
      disputed: summary.disputed ?? 0,
      matched: (summary.matched ?? 0) + (summary.url_matched ?? 0),
      confirmed: summary.confirmed ?? 0,
      ai_confirmed: summary.ai_confirmed ?? 0,
      model_pending: summary.model_pending ?? 0,
      attrs_pending: summary.attrs_pending ?? 0,
      invalid_model: summary.invalid_model ?? 0,
      excluded: summary.excluded ?? 0,
      ignored: summary.ignored ?? 0,
      filtered: filteredData?.total ?? 0,
    }
    if (counts[activeTab] === 0) {
      const nextTab = (Object.entries(counts).find(([, count]) => count > 0)?.[0] ?? 'text_only') as ReviewTabKey
      if (nextTab !== activeTab) {
        resetBatchSelection()
        setActiveTab(nextTab)
      }
    }
  }, [summary, activeTab, filteredData?.total, rerunningRules, reviewQueueKey])

  // 组件卸载时清理轮询计时器，防止离开页面后仍持续请求
  useEffect(() => {
    return () => {
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current)
        pollTimerRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    return () => {
      if (exportPollRef.current) {
        clearInterval(exportPollRef.current)
        exportPollRef.current = null
      }
    }
  }, [])

  const setTransferNoticeBaseline = (jobId: number | null, since: string) => {
    transferNoticeJobRef.current = jobId
    transferNoticeSinceRef.current = since
    transferNoticeCheckedAtRef.current = null
    setTransferNoticeVisible(false)
    setTransferNoticeCount(0)
    setTransferNoticeCheckedAt(null)
    setTransferNoticeSince(since)
  }

  const resetTransferNoticeBaseline = (jobId: number | null, since = '') => {
    setTransferNoticeBaseline(jobId, jobId ? since : '')
  }

  const acknowledgeTransferNotice = (jobId: number | null) => {
    const checkedAt = transferNoticeCheckedAtRef.current
    if (!checkedAt) {
      setTransferNoticeVisible(false)
      setTransferNoticeCount(0)
      return
    }
    setTransferNoticeBaseline(jobId, checkedAt)
  }

  useEffect(() => {
    if (!selectedJobId) {
      resetTransferNoticeBaseline(null)
      return
    }
    const jobId = selectedJobId
    let active = true
    setTransferNoticeBaseline(jobId, '')
    getTransferNotice(jobId, '1970-01-01T00:00:00').then(resp => {
      if (!active || transferNoticeJobRef.current !== jobId) return
      setTransferNoticeBaseline(jobId, resp.data.checked_at)
    }).catch(() => {
      if (!active || transferNoticeJobRef.current !== jobId) return
      setTransferNoticeBaseline(jobId, '')
    })
    return () => { active = false }
  }, [selectedJobId])

  useEffect(() => {
    if (!selectedJobId || !transferNoticeSince) return
    const requestJobId = selectedJobId
    const requestSince = transferNoticeSince
    const poll = async () => {
      try {
        const resp = await getTransferNotice(requestJobId, requestSince)
        if (transferNoticeJobRef.current !== requestJobId || transferNoticeSinceRef.current !== requestSince) return
        const data = resp.data
        if (data.new_count > 0) {
          setTransferNoticeVisible(true)
          setTransferNoticeCount(data.new_count)
          setTransferNoticeCheckedAt(data.checked_at)
        }
      } catch {
        // keep the last visible state; polling retries on the next tick
      }
    }
    poll()
    transferPollRef.current = setInterval(poll, 15000)
    return () => {
      if (transferPollRef.current) clearInterval(transferPollRef.current)
      transferPollRef.current = null
    }
  }, [selectedJobId, transferNoticeSince])

  // 选任务后自动拉取摘要 + 发布历史；若后台匹配正在运行则自动恢复轮询
  useEffect(() => {
    if (!selectedJobId) return
    const jobId = selectedJobId
    fetchSummary()
      .catch(() => { if (transferNoticeJobRef.current === jobId) setSummary(null) })
    if (canUseProducts) {
      listPublishJobs(jobId)
        .then(r => { if (transferNoticeJobRef.current === jobId) setPublishJobs(r.data.data ?? []) })
        .catch(() => { if (transferNoticeJobRef.current === jobId) setPublishJobs([]) })
    } else setPublishJobs([])
    loadDisabled()
    // 检查是否有正在运行的匹配任务（切走后回来时恢复进度显示）
    getMatchProgress(jobId).then(res => {
      if (transferNoticeJobRef.current !== jobId) return
      const p: MatchProgress = res.data
      if (p.status === 'running') {
        setRunning(true)
        setMatchProgress(p)
        startPolling(jobId)
      }
    }).catch(() => {})
  }, [selectedJobId, topBrandsOnly, isPowerBankJob, canUseProducts])

  const startPolling = (jobId: number) => {
    if (pollTimerRef.current) clearInterval(pollTimerRef.current)
    pollTimerRef.current = setInterval(async () => {
      try {
        const res = await getMatchProgress(jobId)
        if (transferNoticeJobRef.current !== jobId) return
        const p: MatchProgress = res.data
        setMatchProgress(p)
        if (p.status === 'done') {
          clearInterval(pollTimerRef.current!)
          pollTimerRef.current = null
          setRunning(false)
          message.success(`匹配完成：已匹配 ${p.matched} 条，待确认 ${p.total - p.matched} 条`)
          fetchSummary(jobId)
          refreshPending()
        } else if (p.status === 'error') {
          clearInterval(pollTimerRef.current!)
          pollTimerRef.current = null
          setRunning(false)
          message.error(`匹配出错：${p.error}`)
        } else if (p.status === 'idle') {
          // 后端重启导致进度状态丢失，停止轮询
          clearInterval(pollTimerRef.current!)
          pollTimerRef.current = null
          setRunning(false)
          setMatchProgress(null)
        }
      } catch {
        // 网络抖动时忽略，继续轮询
      }
    }, 1500)
  }

  const handleRunMatch = async () => {
    if (!selectedJobId) { message.warning('请先选择清洗任务'); return }
    setRunning(true)
    setSummary(null)   // 清除旧统计，避免展示中间批次的半成品数据
    setMatchProgress({ status: 'running', total: 0, processed: 0, matched: 0, rate: null, eta_seconds: null })
    try {
      await runMatch(selectedJobId)
    } catch {
      setRunning(false)
      setMatchProgress(null)
      return
    }
    startPolling(selectedJobId)
  }

  const refreshReviewWorkbench = async (matchId: number) => {
    // The handler captures the location at submission. A late save must not
    // move the user away from a row/task/filter they selected in the meantime.
    if (reviewLocationRef.current !== reviewLocationKey || selectedReviewId !== matchId) return
    completedReviewQueueRef.current = reviewQueueKey
    const navigation = { queryKey: reviewQueryKey, locationKey: reviewLocationKey, before: (pendingData?.items ?? []).map((item: PendingItem) => item.id), matchId }
    setReviewNavigation(navigation)
    fetchSummary()
    try {
      const result = await refreshPendingAsync()
      if (reviewLocationRef.current !== reviewLocationKey) return
      setReviewNavigation({ ...navigation, result })
    } catch {
      setReviewNavigation(current => current?.queryKey === navigation.queryKey ? null : current)
      message.error('列表刷新失败，请重试；已保存的处理结果不会撤销')
    }
  }

  const doSearchCleanTasks = (keyword: string, overrideFilters?: TransferFilters) => {
    setTransferKeyword(keyword)
    if (debouncedSearchClean.current) {
      window.clearTimeout(debouncedSearchClean.current)
    }
    setTransferSearching(true)
    const filters = overrideFilters ?? {
      category: transferCategoryFilter,
      platform: transferPlatformFilter,
      month: transferMonthFilter,
    }
    const seq = ++transferSearchSeqRef.current
    debouncedSearchClean.current = window.setTimeout(async () => {
      try {
        const excludeId = reviewDetail?.clean_job_id
        const res = await searchCleanTasks({
          keyword: keyword.trim() || undefined,
          exclude_id: excludeId,
          category_code: filters.category,
          platform: filters.platform,
          month: filters.month,
          limit: 50,
        })
        if (seq !== transferSearchSeqRef.current) return
        setTransferOptions(res.data)
      } catch (e: any) {
        if (seq !== transferSearchSeqRef.current) return
        message.error(e?.response?.data?.detail || '搜索清洗任务失败')
      } finally {
        if (seq === transferSearchSeqRef.current) setTransferSearching(false)
      }
    }, 300)
  }

  const openTransferModal = () => {
    const defaultFilters = getDefaultTransferFilters(selectedJob)
    setTransferTargetId(undefined)
    setTransferOptions([])
    setTransferError(null)
    setTransferKeyword('')
    setTransferCategoryFilter(defaultFilters.category)
    setTransferPlatformFilter(defaultFilters.platform)
    setTransferMonthFilter(defaultFilters.month)
    setTransferModalOpen(true)
    doSearchCleanTasks('', defaultFilters)
  }

  const handleTransferSubmit = async () => {
    if (!reviewDetail || !transferTargetId) return
    setTransferSubmitting(true)
    setTransferError(null)
    try {
      await transferMatchItem(reviewDetail.id, transferTargetId)
      const target = transferOptions.find(x => x.id === transferTargetId)
      message.success(`已转移到 ${target?.task_name || `任务#${transferTargetId}`}`)
      setTransferModalOpen(false)
      // 当前条已离开本任务，自动跳到下一条并刷新工作台
      refreshReviewWorkbench(reviewDetail.id)
    } catch (e: any) {
      setTransferError(e?.response?.data?.detail || '转移失败')
    } finally {
      setTransferSubmitting(false)
    }
  }

  const refreshCurrentJobState = () => {
    if (!selectedJobId) return
    resetBatchSelection()
    setSelectedFilteredIds(new Set())
    setSelectedReviewId(null)
    setSelectedFilteredId(null)
    setReviewDetail(null)
    setFilteredDetail(null)
    setReviewReason('')
    setSelectedModels({})
    setPage(1)
    refreshJobs()
    fetchSummary()
    refreshPending()
    loadDisabled()
  }

  const handleModelReviewChanged = async (jobId: number) => {
    if (transferNoticeJobRef.current !== jobId) return
    await fetchSummary(jobId)
    if (transferNoticeJobRef.current !== jobId) return
    refreshJobs()
    refreshPending()
    setSelectedReviewId(null)
    setReviewDetail(null)
    setSelectedModels({})
    resetBatchSelection()
  }

  const refreshTransferNoticeAfterReload = async () => {
    if (!selectedJobId) return
    const jobId = selectedJobId
    try {
      const [summaryResp] = await Promise.all([
        getMatchSummary(jobId),
        refreshJobsAsync(),
        refreshPendingAsync(),
        loadDisabled(),
      ])
      if (transferNoticeJobRef.current !== jobId) return
      setSummary(summaryResp.data)
      setSelectedReviewId(null)
      setSelectedFilteredId(null)
      setReviewDetail(null)
      setFilteredDetail(null)
      setReviewReason('')
      setSelectedModels({})
      setPage(1)
      acknowledgeTransferNotice(jobId)
    } catch {
      // keep the current notice and selection state if the reload does not complete
    }
  }

  const dismissTransferNotice = () => {
    resetTransferNoticeBaseline(selectedJobId)
  }

  const handleRerunWithCurrentRules = async () => {
    if (!selectedJobId) { message.warning('请先选择清洗任务'); return }
    Modal.confirm({
      title: '应用规则并重新处理当前任务？',
      content: '将使用最新干预规则重新处理当前任务。已沉淀 URL 映射的人工确认结果会自动复用，系统也会按原始行恢复未被过滤记录的已确认、已排除和已忽略状态。被新规则过滤的数据将进入干扰项存档。已有发布结果不会自动更新，完成复核后请重新发布到分析库。',
      onOk: async () => {
        setRerunningRules(true)
        try {
          const res = await rerunCleanTaskWithCurrentRules(selectedJobId)
          const restoredReviewCount = res.data.restored_review_count ?? res.data.restored_confirmed_count
          message.success(`重新处理完成：清洗后 ${res.data.row_out} 条，过滤 ${res.data.filtered_count} 条，恢复人工审核 ${restoredReviewCount} 条`)
          // Reprocessing replaces row IDs. Load the new queue before allowing
          // the selection effects to choose a detail row again.
          await refreshFilteredAsync()
          if (activeTab !== 'filtered') await refreshPendingAsync()
          refreshCurrentJobState()
        } catch (err: any) {
          message.error(err?.response?.data?.detail || '重新处理失败，请稍后重试')
          refreshJobs()
        } finally {
          setRerunningRules(false)
        }
      },
    })
  }

  const handleBatchConfirm = async () => {
    if (!selectedJobId) return
    const useFilterMode = batchAllPages
    const filter: BatchConfirmFilter = {
      tab: activeTab as 'text_only' | 'pending',
      keyword: keyword || null,
      search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
      category_name: categoryName ?? null,
      sort_by: sortBy as BatchConfirmFilter['sort_by'],
      top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : null,
    }
    let distributionLines: string[] = []
    let processCount = 0
    let truncatedNote = ''

    if (useFilterMode) {
      setBatchConfirmIds([])
      let preview
      try {
        const resp = await previewBatchConfirmMatch(selectedJobId, filter)
        preview = resp.data
      } catch (err: any) {
        message.error(err?.response?.data?.detail || '预览候选分布失败')
        return
      }
      if (preview.total_valid === 0) {
        message.info('没有可确认的有效候选')
        return
      }
      processCount = preview.total_valid
      if (preview.total_valid > 500) {
        truncatedNote = `\n※ 超出单次上限，将只处理前 500 条，剩余 ${preview.total_valid - 500} 条请再次执行。`
        processCount = 500
      }
      distributionLines = preview.candidate_distribution.map(d =>
        `  · ${candidateDistributionLabel(d.brand_code, d.model_code, d.model_name, d.series)} × ${d.count}`,
      )
    } else {
      if (selectedBatchIds.size === 0) return
      const items = pendingData?.items ?? []
      const confirmableIds = items
        .filter((i: PendingItem) => selectedBatchIds.has(i.id) && isCandidateValidForBatch(i).ok)
        .map((i: PendingItem) => i.id)
      if (confirmableIds.length === 0) {
        message.info('当前选择中没有可确认的有效候选；仍可点击批量忽略')
        return
      }
      setBatchConfirmIds(confirmableIds)
      processCount = confirmableIds.length
      // 本地聚合展示
      const dist = new Map<string, number>()
      items.filter((i: PendingItem) => confirmableIds.includes(i.id)).forEach((i: PendingItem) => {
        const top = getTopCandidate(i)
        if (!top) return
        const k = candidateDistributionLabel(top.brand_code, top.model_code, top.model_name, top.series)
        dist.set(k, (dist.get(k) ?? 0) + 1)
      })
      distributionLines = Array.from(dist.entries()).map(([k, v]) => `  · ${k} × ${v}`)
    }

    setBatchConfirmUseFilterMode(useFilterMode)
    setBatchConfirmFilter(filter)
    setBatchConfirmProcessCount(processCount)
    setBatchConfirmDistributionLines(distributionLines)
    setBatchConfirmTruncatedNote(truncatedNote)
    setBatchModelId(null)
    setBatchModelOptions([])
    setBatchConfirmModalOpen(true)
  }

  const submitBatchConfirm = async () => {
    if (!selectedJobId || !batchConfirmFilter) return
    if (!batchModelId) {
      message.warning('请选择确认型号')
      return
    }
    setBatchConfirming(true)
    try {
      const { data } = batchConfirmUseFilterMode
        ? await batchConfirmMatch(selectedJobId, { mode: 'filter', filter: batchConfirmFilter, model_id: batchModelId })
        : await batchConfirmMatch(selectedJobId, { mode: 'ids', ids: batchConfirmIds, model_id: batchModelId })
      showBatchResult(data)
      setBatchConfirmModalOpen(false)
      refreshPending()
      fetchSummary()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '批量确认失败')
    } finally {
      setBatchConfirming(false)
    }
  }

  const openWhiteLabelClassify = async () => {
    if (!selectedJobId) return
    const category = selectedJob?.category_code || selectedJob?.dispatch_category_code
    if (!category) {
      message.warning('当前任务缺少品类，无法归为白牌')
      return
    }
    try {
      const { data } = await listWhiteLabelModels(category)
      if (!data.length) {
        message.warning('该品类还没有白牌占位型号，请先在「规则管理 → 白牌归类」配置')
        return
      }
      setWhiteLabelClassifyModels(data)
      setWhiteLabelClassifyModelId(null)
      setWhiteLabelClassifyOpen(true)
    } catch {
      // handled by interceptor
    }
  }

  const submitWhiteLabelClassify = async () => {
    if (!selectedJobId) return
    if (!whiteLabelClassifyModelId) {
      message.warning('请选择白牌类型')
      return
    }
    const useFilterMode = batchAllPages
    setWhiteLabelClassifying(true)
    try {
      const payload: Parameters<typeof classifyWhiteLabel>[1] = {
        mode: useFilterMode ? 'filter' : 'ids',
        model_id: whiteLabelClassifyModelId,
      }
      if (useFilterMode) {
        payload.filter = {
          tab: activeTab === 'unidentified_brand' ? 'unidentified_brand' : activeTab,
          keyword: keyword || null,
          search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
          category_name: categoryName ?? null,
          sort_by: sortBy,
          top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : null,
        }
      } else {
        payload.ids = Array.from(selectedBatchIds)
      }
      const { data } = await classifyWhiteLabel(selectedJobId, payload)
      message.success(`已归为白牌 ${data.success} 条${data.failed ? `，失败 ${data.failed} 条` : ''}`)
      setWhiteLabelClassifyOpen(false)
      refreshCurrentJobState()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '批量归白牌失败')
    } finally {
      setWhiteLabelClassifying(false)
    }
  }

  const handleBatchIgnore = () => {
    if (!selectedJobId) return
    const useFilterMode = batchAllPages
    const filter: BatchIgnoreFilter = {
      tab: activeTab as BatchIgnoreFilter['tab'],
      keyword: keyword || null,
      search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
      category_name: categoryName ?? null,
      sort_by: sortBy as BatchIgnoreFilter['sort_by'],
      top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : null,
      price_min: priceMin,
      price_max: priceMax,
      sales_min: salesMin,
      sales_max: salesMax,
    }
    const count = useFilterMode ? (pendingData?.total ?? 0) : selectedBatchIds.size
    if (count === 0) {
      message.info('请先选择要忽略的数据')
      return
    }
    Modal.confirm({
      title: `确认忽略 ${count} 条数据？`,
      content: '忽略后仅在本次任务中停止处理，不会参与其他匹配；后续仍可通过“已忽略”分类恢复，并会随任务导出到「已忽略」Sheet。已发布的任务需重新发布以更新分析库。',
      okText: '确认忽略',
      cancelText: '取消',
      okButtonProps: { danger: true },
      onOk: async () => {
        setBatchIgnoring(true)
        try {
          const payload = useFilterMode
            ? { mode: 'filter' as const, filter }
            : { mode: 'ids' as const, ids: Array.from(selectedBatchIds) }
          const { data } = await batchIgnoreMatches(selectedJobId, payload)
          const ignoredCount = data.ignored ?? data.success ?? 0
          const failedCount = data.failed ?? 0
          if (data.truncated) {
            message.warning(`本次已忽略 ${ignoredCount} 条，超出单次上限的记录请再次执行批量忽略`)
          } else if (failedCount > 0) {
            message.warning(`已忽略 ${ignoredCount} 条，${failedCount} 条处理失败`)
          } else {
            message.success(`已忽略 ${ignoredCount} 条`)
          }
          resetBatchSelection()
          refreshPending()
          fetchSummary()
        } catch (err: any) {
          message.error(err?.response?.data?.detail || '批量忽略失败')
        } finally {
          setBatchIgnoring(false)
        }
      },
    })
  }

  const handleBatchExclude = () => {
    if (!selectedJobId) return
    const useFilterMode = batchAllPages
    const filter: BatchIgnoreFilter = {
      tab: activeTab as BatchIgnoreFilter['tab'],
      keyword: keyword || null,
      search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
      category_name: categoryName ?? null,
      sort_by: sortBy as BatchIgnoreFilter['sort_by'],
      top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : null,
      price_min: priceMin,
      price_max: priceMax,
      sales_min: salesMin,
      sales_max: salesMax,
    }
    const count = useFilterMode ? (pendingData?.total ?? 0) : selectedBatchIds.size
    if (count === 0) {
      message.info('请先选择要排除的数据')
      return
    }
    Modal.confirm({
      title: `确认排除 ${count} 条数据？`,
      content: '排除后的数据不会发布，也不会写入 URL 映射库；同时会写入排除沉淀库，后续同品类任务复核时自动沿用。可在「已排除」分类撤销。',
      okText: '确认排除',
      cancelText: '取消',
      okButtonProps: { danger: true },
      onOk: async () => {
        setBatchExcluding(true)
        try {
          const payload = useFilterMode
            ? { mode: 'filter' as const, filter }
            : { mode: 'ids' as const, ids: Array.from(selectedBatchIds) }
          const { data } = await batchExcludeMatches(selectedJobId, payload)
          const excludedCount = data.excluded ?? data.success ?? 0
          const failedCount = data.failed ?? 0
          if (data.truncated) {
            message.warning(`本次已排除 ${excludedCount} 条，超出单次上限的记录请再次执行一键排除`)
          } else if (failedCount > 0) {
            message.warning(`已排除 ${excludedCount} 条，${failedCount} 条处理失败`)
          } else {
            message.success(`已排除 ${excludedCount} 条`)
          }
          resetBatchSelection()
          refreshPending()
          fetchSummary()
        } catch (err: any) {
          message.error(err?.response?.data?.detail || '一键排除失败')
        } finally {
          setBatchExcluding(false)
        }
      },
    })
  }

  const handleBatchRestore = () => {
    if (!selectedJobId) return
    const useFilterMode = batchAllPages
    const filter: BatchRestoreFilter = {
      tab: 'ignored',
      keyword: keyword || null,
      search_by: searchBy === 'matched_reason' ? 'item_name' : searchBy,
      category_name: categoryName ?? null,
      sort_by: sortBy as BatchRestoreFilter['sort_by'],
      top_brands: topBrandsOnly && isPowerBankJob ? TOP_BRANDS_LIMIT : null,
      price_min: priceMin,
      price_max: priceMax,
      sales_min: salesMin,
      sales_max: salesMax,
    }
    const count = useFilterMode ? (pendingData?.total ?? 0) : selectedBatchIds.size
    if (count === 0) {
      message.info('请先选择要恢复的数据')
      return
    }
    Modal.confirm({
      title: `确认恢复 ${count} 条数据？`,
      content: '恢复后会回到忽略前的状态，并重新进入匹配/复核流程。',
      okText: '确认恢复',
      cancelText: '取消',
      onOk: async () => {
        setBatchRestoring(true)
        try {
          const payload = useFilterMode
            ? { mode: 'filter' as const, filter }
            : { mode: 'ids' as const, ids: Array.from(selectedBatchIds) }
          const { data } = await batchRestoreMatches(selectedJobId, payload)
          const restoredCount = data.restored ?? data.success ?? 0
          const failedCount = data.failed ?? 0
          if (data.truncated) {
            message.warning(`本次已恢复 ${restoredCount} 条，超出单次上限的记录请再次执行批量恢复`)
          } else if (failedCount > 0) {
            message.warning(`已恢复 ${restoredCount} 条，${failedCount} 条处理失败`)
          } else {
            message.success(`已恢复 ${restoredCount} 条`)
          }
          resetBatchSelection()
          refreshPending()
          fetchSummary()
        } catch (err: any) {
          message.error(err?.response?.data?.detail || '批量恢复失败')
        } finally {
          setBatchRestoring(false)
        }
      },
    })
  }

  const showBatchResult = (data: BatchConfirmResult) => {
    if (data.failed === 0) {
      message.success(data.model_pending ? `已保存 ${data.success} 条，其中 ${data.model_pending} 条属性待补` : `已确认 ${data.success} 条`)
      resetBatchSelection()
      return
    }
    const failedIds = new Set(data.failures.map(f => f.id))
    const nextSelected = new Set<number>()
    failedIds.forEach(id => nextSelected.add(id))  // 失败条目保持勾选
    setSelectedBatchIds(nextSelected)
    setBatchAllPages(false)
    Modal.info({
      title: `成功 ${data.success} 条，失败 ${data.failed} 条`,
      width: 640,
      content: (
        <Table
          size="small"
          pagination={false}
          rowKey="id"
          dataSource={data.failures}
          scroll={{ y: 320 }}
          columns={[
            { title: '商品', dataIndex: 'item_name', ellipsis: true },
            { title: '失败原因', dataIndex: 'reason', width: 220 },
          ]}
        />
      ),
      okText: '知道了',
    })
  }

  const openInvalidModelModal = () => {
    setBatchModelId(null)
    setBatchModelOptions([])
    setInvalidModelModalOpen(true)
  }

  const submitInvalidModelReassign = async () => {
    if (!selectedJobId) return
    if (!batchModelId) {
      message.warning('请选择要指定的型号')
      return
    }
    setInvalidModelReassigning(true)
    try {
      const { data } = await reassignInvalidModel(selectedJobId, batchModelId)
      if (data.failed === 0) {
        message.success(`已重新指定 ${data.success} 条`)
      } else {
        message.warning(`成功 ${data.success} 条，失败 ${data.failed} 条`)
      }
      setInvalidModelModalOpen(false)
      refreshPending()
      fetchSummary()
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '批量重新指定失败')
    } finally {
      setInvalidModelReassigning(false)
    }
  }

  const handleDispute = async () => {
    if (!disputeTarget || disputeSavingRef.current) return
    const reason = disputeReason.trim()
    if (!reason || reason.length > 500) {
      setDisputeError('请填写1—500字的争议原因')
      return
    }
    const target = disputeTarget
    if (target.jobId !== selectedJobId) return
    disputeSavingRef.current = true
    setDisputeSaving(true)
    setDisputeError('')
    try {
      await confirmMatch(target.id, { disputed: true, reason })
      if (transferNoticeJobRef.current !== target.jobId) return
      setDisputeTarget(null)
      message.success('已移入争议复核，保留已保存的型号')
      refreshReviewWorkbench(target.id)
      refreshJobs()
    } catch (err: any) {
      if (transferNoticeJobRef.current === target.jobId) {
        setDisputeError(err?.response?.data?.detail || '暂存争议失败，请重试')
      }
    } finally {
      disputeSavingRef.current = false
      setDisputeSaving(false)
    }
  }

  const handleExclude = async (matchId: number) => {
    const reason = reviewReason.trim()
    setConfirmingIds(prev => new Set(prev).add(matchId))
    try {
      await confirmMatch(matchId, { excluded: true, reason: reason || undefined })
      message.success('已排除')
      refreshReviewWorkbench(matchId)
    } finally {
      setConfirmingIds(prev => { const s = new Set(prev); s.delete(matchId); return s })
    }
  }

  const handleIgnore = async (matchId: number) => {
    setConfirmingIds(prev => new Set(prev).add(matchId))
    try {
      await confirmMatch(matchId, { ignored: true, reason: reviewReason.trim() || undefined })
      message.success('已忽略')
      refreshReviewWorkbench(matchId)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '忽略失败')
    } finally {
      setConfirmingIds(prev => { const s = new Set(prev); s.delete(matchId); return s })
    }
  }

  const handleRevert = async (matchId: number) => {
    setConfirmingIds(prev => new Set(prev).add(matchId))
    try {
      await revertMatch(matchId)
      message.success('已撤销，恢复到操作前状态')
      refreshReviewWorkbench(matchId)
    } finally {
      setConfirmingIds(prev => { const s = new Set(prev); s.delete(matchId); return s })
    }
  }

  const handleSelectCandidate = async (matchId: number, modelId: number) => {
    const rememberSelection = recentModelSelection.beginSelection(modelId)
    setConfirmingIds(prev => new Set(prev).add(matchId))
    try {
      const result = await confirmMatch(matchId, { model_id: modelId })
      rememberSelection()
      message.success(modelSelectionFeedback(result.data.match_status))
      await refreshReviewWorkbench(matchId)
    } catch { /* API interceptor */ }
    finally { setConfirmingIds(prev => { const next = new Set(prev); next.delete(matchId); return next }) }
  }

  const handleSelectOtherModel = async (matchId: number, modelId: number) => {
    const rememberSelection = recentModelSelection.beginSelection(modelId)
    setConfirmingIds(prev => new Set(prev).add(matchId))
    setSelectedModels(prev => ({ ...prev, [matchId]: modelId }))
    try {
      const result = await confirmMatch(matchId, { model_id: modelId })
      rememberSelection()
      message.success(modelSelectionFeedback(result.data.match_status))
      await refreshReviewWorkbench(matchId)
    } catch { /* API interceptor */ }
    finally { setConfirmingIds(prev => { const next = new Set(prev); next.delete(matchId); return next }) }
  }

  const handleFilteredAction = async (ids: number[], exclude = false) => {
    if (!selectedJobId || !ids.length || filteredActionBusyRef.current) return
    if (ids.length > 500) { message.warning('单次最多恢复 500 条，请减少勾选'); return }
    const jobId = selectedJobId
    const scope = filteredSelectionScope
    const location = reviewLocationKey
    filteredActionBusyRef.current = true
    setFilteredActionBusy(true)
    try {
      const result = exclude
        ? await excludeFilteredItem(ids[0])
        : await recoverFilteredItemsBatch(ids, jobId)
      message.success(exclude ? '已移入当前任务的已排除队列，可在那里撤销' : `已恢复 ${'recovered' in result.data ? result.data.recovered : 0} 条并完成匹配`)
      refreshJobs()
      if (transferNoticeJobRef.current !== jobId) return
      if (filteredSelectionScopeRef.current === scope) {
        setSelectedFilteredIds(current => new Set([...current].filter(id => !ids.includes(id))))
      }
      if (reviewLocationRef.current === location) {
        setSelectedFilteredId(current => current != null && ids.includes(current) ? null : current)
        setFilteredDetail(current => current && ids.includes(current.id) ? null : current)
      }
      refreshFiltered()
      refreshPending()
      fetchSummary()
    } catch {
      // The API interceptor displays the error; preserve selection for retry
      // and consume the rejection from the confirmation popup.
    } finally {
      filteredActionBusyRef.current = false
      setFilteredActionBusy(false)
    }
  }

  const handleRecoverFilteredItem = async (item: FilteredItemOut) => {
    const location = filteredLocation
    if (activeTab !== 'filtered' || selectedJobId !== item.clean_job_id || selectedFilteredId !== item.id || filteredData?.filteredQueryKey !== filteredQueryKey || filteredLocationRef.current !== location) return
    const navigation = { queryKey: filteredQueryKey, location, before: (filteredData?.items ?? []).map((row: FilteredItemOut) => row.id), itemId: item.id }
    if (filteredActionBusyRef.current) return
    filteredActionBusyRef.current = true
    setFilteredActionBusy(true)
    setRecoveringFilteredIds(prev => new Set(prev).add(item.id))
    try {
      await recoverFilteredItem(item.id)
      message.success('已恢复到当前任务并完成匹配，可在对应复核队列查看')
      refreshJobs()
      if (transferNoticeJobRef.current !== item.clean_job_id) return
      if (filteredSelectionScopeRef.current === filteredSelectionScope) {
        setSelectedFilteredIds(current => new Set([...current].filter(id => id !== item.id)))
      }
      refreshPending()
      fetchSummary()
      // A manual selection, task/filter/page change takes priority over this save.
      if (filteredLocationRef.current !== location || selectedFilteredId !== item.id) {
        refreshFiltered()
        return
      }
      setFilteredNavigation(navigation)
      // useRequest leaves cancelled refresh promises pending. Do not keep the
      // recovery action locked when the user changes task/filter during reload.
      void refreshFilteredAsync().then(result => {
        if (filteredLocationRef.current !== location) return
        setFilteredNavigation({ ...navigation, result })
      }, () => {
        setFilteredNavigation(current => current?.location === location ? null : current)
        message.error('商品已恢复，列表刷新失败，请刷新列表后继续处理')
      })
    } catch {
      // The API interceptor reports recovery failures; retain this row for retry.
    } finally {
      filteredActionBusyRef.current = false
      setFilteredActionBusy(false)
      setRecoveringFilteredIds(prev => { const s = new Set(prev); s.delete(item.id); return s })
    }
  }

  const handlePublish = async () => {
    if (!selectedJobId) { message.warning('请先选择清洗任务'); return }
    if (!summary || (taskReadyCount === 0 && !hasSuccessfulPublish)) {
      message.warning('没有可发布的已匹配数据')
      return
    }
    if (taskReadyCount === 0) {
      const confirmed = await new Promise<boolean>(resolve => {
        Modal.confirm({
          title: '确认清空本任务的已发布结果？',
          content: '当前没有可发布的已匹配数据。继续发布会移除分析库中本任务之前发布的全部结果，不影响其他任务。',
          okText: '确认重新发布',
          cancelText: '取消',
          okButtonProps: { danger: true },
          onOk: () => { resolve(true) },
          onCancel: () => { resolve(false) },
        })
      })
      if (!confirmed) return
    }
    setPublishing(true)
    try {
      if (selectedJob?.category_code && selectedJob.platform && selectedJob.month) {
        try {
          const poolSummary = await getCleanMonthlyPool({
            category_code: selectedJob.category_code,
            platform: selectedJob.platform,
            month: selectedJob.month,
          }).then(r => r.data)
          const pendingInScope = poolSummary.reduce((sum, item) => sum + item.pending_count, 0)
          if (pendingInScope > 0) {
            message.info(`该任务范围还有 ${pendingInScope} 条数据未进入清洗任务，本次发布不会包含这些数据。`, 6)
          }
        } catch (error) {
          console.warn('Failed to load monthly clean pool before publishing', error)
        }
      }
      const res = await runPublish(selectedJobId)
      const { published_count, skipped_pending_count } = res.data.data
      message.success(`发布成功，共写入 ${published_count} 条到分析库`)
      const blockedCount = skipped_pending_count + (summary?.text_only ?? 0) + (summary?.disputed ?? 0)
      if (blockedCount > 0) {
        message.warning(
          `另有 ${skipped_pending_count} 条待处理（含机型待核对、待补属性）、${summary?.text_only ?? 0} 条URL映射待确认、${summary?.disputed ?? 0} 条争议未发布`,
          6,
        )
      }
      // 刷新发布历史
      listPublishJobs(selectedJobId).then(r => setPublishJobs(r.data.data ?? []))
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '发布失败')
    } finally {
      setPublishing(false)
    }
  }

  const stopExportPoll = () => {
    if (exportPollRef.current) {
      clearInterval(exportPollRef.current)
      exportPollRef.current = null
    }
  }

  const exportBlockedReason = !summary || summary.clean_job_id !== selectedJobId
    ? '正在核对整个任务的处理状态，请稍后'
    : selectedJob && !['reviewing', 'done', 'published'].includes(selectedJob.status)
      ? '清洗任务尚未处理完成，请等待处理完成或重试后再导出'
    : reviewTodoCount(summary) + (summary.invalid_model ?? 0) > 0
      ? '请先完成整个任务的处理：未识别品牌、URL映射待确认、待确认、争议复核、型号失效、机型待核对和待补属性须全部清空后才能导出'
      : ''

  const handleExport = async () => {
    if (exportPollRef.current) return
    if (!selectedJobId) { message.warning('请先选择清洗任务'); return }
    if (exportBlockedReason) { message.warning(exportBlockedReason); return }
    setExporting(true)
    setExportProgress(0)
    setExportError('')
    setExportProgressVisible(true)
    try {
      const res = await triggerExport({ clean_job_id: selectedJobId, filename_prefix: '匹配结果' })
      const { job_id: jobId } = res.data as { job_id: number }

      let pollFailCount = 0
      exportPollRef.current = setInterval(async () => {
        try {
          const jobRes = await getExportJob(jobId)
          const job = jobRes.data as {
            status: string; token?: string | null; error_msg?: string | null; rows?: number
          }
          pollFailCount = 0
          if (job.status === 'running') setExportProgress(50)
          if (job.status === 'done' && job.token) {
            stopExportPoll()
            setExportProgress(100)
            setTimeout(() => {
              setExportProgressVisible(false)
              setExporting(false)
              const a = document.createElement('a')
              a.href = getDownloadUrl(job.token!)
              a.click()
            }, 800)
          } else if (job.status === 'error') {
            stopExportPoll()
            setExportError(job.error_msg || '导出失败，请重试')
            setExporting(false)
          }
        } catch {
          pollFailCount++
          if (pollFailCount >= 10) {
            stopExportPoll()
            setExportError('网络异常，请刷新后重试')
            setExporting(false)
          }
        }
      }, 1000)
    } catch (err: any) {
      message.error(err?.response?.data?.detail || '导出失败，请刷新任务后重试')
      fetchSummary().catch(() => {})
      setExportProgressVisible(false)
      setExporting(false)
    }
  }

  const loadDisabled = async (page = 1) => {
    if (!selectedJobId) return
    const jobId = selectedJobId
    setDisabledLoading(true)
    try {
      const res = await listDisabled(jobId, page)
      if (transferNoticeJobRef.current !== jobId) return
      setDisabledItems(res.data.items ?? [])
      setDisabledTotal(res.data.total)
      setDisabledPage(page)
    } finally {
      if (transferNoticeJobRef.current === jobId) setDisabledLoading(false)
    }
  }

  const publishColumns = [
    { title: '发布ID', dataIndex: 'id', width: 70 },
    { title: '写入条数', dataIndex: 'published_count', width: 90 },
    {
      title: '状态', dataIndex: 'status', width: 80,
      render: (v: string) => <Tag color={v === 'done' ? 'green' : 'red'}>{v}</Tag>
    },
    {
      title: '发布时间', dataIndex: 'created_at',
      render: (v: string) => v || '-'
    },
  ]

  const pendingTabCount = activeTab === 'pending' && whiteLabelOnly
    ? (pendingData?.total ?? 0)
    : (summaryView?.pending ?? 0)

  const queueTabs: Array<{ key: ReviewTabKey; label: string; count: number; color: string }> = [
    { key: 'unidentified_brand', label: '未识别品牌', count: summaryView?.unidentified_brand ?? 0, color: '#722ed1' },
    { key: 'text_only', label: 'URL映射待确认', count: summaryView?.text_only ?? 0, color: '#d48806' },
    { key: 'pending', label: '待确认', count: pendingTabCount, color: '#d46b08' },
    { key: 'disputed', label: '争议复核', count: summaryView?.disputed ?? 0, color: '#cf1322' },
    { key: 'matched', label: '已匹配', count: (summaryView?.matched ?? 0) + (summaryView?.url_matched ?? 0), color: '#389e0d' },
    { key: 'invalid_model', label: '型号失效', count: summaryView?.invalid_model ?? 0, color: '#fa541c' },
    { key: 'confirmed', label: '已人工确认', count: summaryView?.confirmed ?? 0, color: '#1677ff' },
    { key: 'ai_confirmed', label: '模型确认', count: summaryView?.ai_confirmed ?? 0, color: '#08979c' },
    { key: 'model_pending', label: '机型待核对', count: summaryView?.model_pending ?? 0, color: '#d48806' },
    { key: 'attrs_pending', label: '待补属性', count: summaryView?.attrs_pending ?? 0, color: '#1677ff' },
    { key: 'excluded', label: '已排除', count: summaryView?.excluded ?? 0, color: '#8c8c8c' },
    { key: 'filtered', label: '干扰项过滤', count: filteredData?.total ?? 0, color: '#fa8c16' },
    { key: 'ignored', label: '已忽略', count: summaryView?.ignored ?? 0, color: '#595959' },
  ]

  const currentQueueTitle = queueTabs.find(tab => tab.key === activeTab)?.label ?? '复核'
  const cleanJobs = jobsData ?? []
  const canRetryMatch = selectedJob?.status === 'failed' || selectedJob?.status === 'error'
  const metadataSummary = isModelView ? summary : summaryView
  const metadataPendingCount = metadataSummary
    ? reviewTodoCount(metadataSummary)
    : selectedJob?.pending_count ?? 0
  const metadataPublishableCount = metadataSummary ? (isModelView ? taskReadyCount : readyCount) : selectedJob?.publishable_count ?? 0

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Modal
        open={!!disputeTarget}
        title="暂存争议"
        okText="移入争议复核"
        cancelText="取消"
        confirmLoading={disputeSaving}
        okButtonProps={{ disabled: !disputeReason.trim() }}
        cancelButtonProps={{ disabled: disputeSaving }}
        closable={!disputeSaving}
        maskClosable={false}
        keyboard={!disputeSaving}
        onOk={handleDispute}
        onCancel={() => { if (!disputeSavingRef.current) setDisputeTarget(null) }}
      >
        <Typography.Paragraph>{disputeTarget?.title}</Typography.Paragraph>
        <Typography.Paragraph type="secondary">
          保留已保存的型号和属性，移入本任务的「争议复核」。争议记录不发布到分析库；本次暂存不新增或修改 URL 映射，先前确认产生的映射仍保留。已发布任务需重新发布以同步结果。
        </Typography.Paragraph>
        <label htmlFor="dispute-reason">争议原因（必填）</label>
        <Input.TextArea
          id="dispute-reason"
          value={disputeReason}
          onChange={event => { setDisputeReason(event.target.value); setDisputeError('') }}
          placeholder="例如：已补型号，但标题与图片配置不一致，需进一步核实"
          maxLength={500}
          showCount
          rows={4}
          disabled={disputeSaving}
        />
        {disputeError && <Alert style={{ marginTop: 24 }} type="error" showIcon message={disputeError} />}
      </Modal>
      <Modal
        open={transferNoticeVisible}
        title={transferNoticeCount > 1
          ? `当前任务有 ${transferNoticeCount} 条新转入记录`
          : '当前任务有新转入记录'}
        okText="刷新查看"
        cancelText="稍后处理"
        onOk={refreshTransferNoticeAfterReload}
        onCancel={dismissTransferNotice}
        maskClosable={false}
      >
        <Typography.Paragraph style={{ marginBottom: 0 }}>
          有其他任务转入了新的记录，请刷新当前任务后查看最新数据。
        </Typography.Paragraph>
      </Modal>
      <Card title="清洗任务详情">
        <Row gutter={16} align="middle">
          <Col>
            <Text strong>当前清洗任务：</Text>
          </Col>
          <Col flex="200px">
            <Select
              style={{ width: '100%' }}
              placeholder="选择任务"
              value={selectedJobId}
              disabled={modelReviewBusy}
              onChange={v => {
                setSearchParams(previous => {
                  const next = new URLSearchParams(previous)
                  next.set('job_id', String(v)); next.delete('model_status')
                  return next
                })
              }}
              options={cleanJobs.map((j: CleanJobItem) => ({
                value: j.id,
                label: `${j.task_name || j.scope_desc || `任务#${j.id}`}｜${j.row_out}条｜${j.created_at?.slice(0, 10) || '-'}`,
              }))}
            />
          </Col>
          <Col>
            <Space size={4}>
              <Text type="secondary">显示币种</Text>
              <Select
                aria-label="显示币种"
                style={{ width: 170 }}
                value={displayCurrency}
                onChange={setDisplayCurrency}
                options={displayCurrencyOptions}
              />
            </Space>
          </Col>
          {translationEnabled && (
            <Col>
              <Space size={4}>
                <Text type="secondary">显示中文翻译</Text>
                <Switch checked={showTranslation} onChange={toggleTranslation} size="small" />
              </Space>
            </Col>
          )}
          {canRetryMatch && (
            <Col>
              <Button
                type="primary"
                icon={<AimOutlined />}
                loading={running}
                onClick={handleRunMatch}
                disabled={!selectedJobId || modelReviewBusy}
              >
                重新匹配
              </Button>
            </Col>
          )}
          {canUseProducts && <Col>
            <Button
              icon={<CloudUploadOutlined />}
              loading={publishing}
              onClick={handlePublish}
              disabled={!selectedJobId || modelReviewBusy || !summary || (taskReadyCount === 0 && !hasSuccessfulPublish)}
              style={{ borderColor: '#52c41a', color: '#52c41a' }}
            >
              发布到分析库
            </Button>
          </Col>}
          <Col>
            <Button
              disabled={!selectedJobId || modelReviewBusy}
              onClick={() => selectedJobId && navigate(`/match-results?job_id=${selectedJobId}`)}
            >
              查看本任务匹配结果
            </Button>
          </Col>
          {canUseProducts && <Col>
            <Button
              icon={<DownloadOutlined />}
              loading={exporting}
              onClick={handleExport}
              title={exportBlockedReason || undefined}
              disabled={!selectedJobId || modelReviewBusy || !!exportBlockedReason}
            >
              导出
            </Button>
          </Col>}
        </Row>
        {canUseProducts && selectedJobId && exportBlockedReason && <Alert style={{ marginTop: 12 }} type="info" showIcon message={exportBlockedReason} />}
      </Card>

      {hasSuccessfulPublish && (
        <Alert
          type="info"
          showIcon
          message="此任务已有发布记录。复核修改（含忽略、恢复）后，请重新发布到分析库以更新结果；忽略不会自动修改已发布数据。"
        />
      )}

      {selectedJob && (
        <Card size="small">
          <Descriptions column={4} size="small" bordered>
            <Descriptions.Item label="任务名称">
              {selectedJob.task_name || selectedJob.scope_desc || `任务 #${selectedJob.id}`}
            </Descriptions.Item>
            <Descriptions.Item label="品类">
              {selectedJob.category_code || selectedJob.dispatch_category_code || '-'}
            </Descriptions.Item>
            <Descriptions.Item label="平台">
              {selectedJob.platform || '全部'}
            </Descriptions.Item>
            <Descriptions.Item label="状态">
              <Tag>{selectedJob.status || '-'}</Tag>
            </Descriptions.Item>
            <Descriptions.Item label="原始行数">
              {formatNumber(selectedJob.row_in)}
            </Descriptions.Item>
            <Descriptions.Item label="清洗后">
              {formatNumber(selectedJob.row_out)}
            </Descriptions.Item>
            <Descriptions.Item label="待处理">
              {formatNumber(metadataPendingCount)}
            </Descriptions.Item>
            <Descriptions.Item label="可发布">
              {formatNumber(metadataPublishableCount)}
            </Descriptions.Item>
          </Descriptions>
        </Card>
      )}

      {selectedJobId && canReviewModels && <Card size="small">
        <Space wrap size={12}>
          <Text strong>处理视图</Text>
          <Segmented aria-label="处理视图" value={isModelView ? 'models' : 'items'} disabled={modelReviewBusy}
            options={[{ value: 'items', label: '商品复核' }, { value: 'models', label: '型号核对与属性' }]}
            onChange={value => setSearchParams(previous => {
              const next = new URLSearchParams(previous)
              next.delete('model_status')
              if (value === 'models') next.set('view', 'models')
              else next.delete('view')
              return next
            })} />
          <Text type="secondary">共用当前任务；型号选用、导出核对和补属性均可在此完成。</Text>
        </Space>
      </Card>}

      {searchParams.get('view') === 'models' && selectedJob && !canReviewModels && <Alert type="info" showIcon
        message="当前品类尚未启用分步型号处理，已显示商品复核视图。" />}

      {isModelView && selectedJobId && <ModelReviewPanel key={selectedJobId} job={selectedJobId}
        initialStatus={modelReviewStatusFromParam(searchParams.get('model_status'))}
        onChanged={handleModelReviewChanged} onBusyChange={setModelReviewBusy} />}

      {isModelView && !canUseProducts && <Alert type="info" showIcon
        message="当前账号可处理并导出机型核对表；成品发布与导出需由具有成品管理权限的账号完成。" />}

      {!isModelView && selectedJobId && summary && summary.total > 0 && (
        <Card size="small">
          <Space wrap>
            <Text>均价批量禁用：</Text>
            <InputNumber
              value={avgPriceThreshold}
              onChange={v => setAvgPriceThreshold(v ?? 200)}
              addonBefore="价格低于"
              addonAfter="元"
              min={0}
              style={{ width: 200 }}
            />
            <Popconfirm
              title={`将禁用价格低于 ${avgPriceThreshold} 元的已匹配数据，是否继续？`}
              onConfirm={async () => {
                if (!selectedJobId) return
                const res = await avgPriceDisable(selectedJobId, avgPriceThreshold)
                message.success(`均价禁用完成，共禁用 ${res.data.disabled_count} 条`)
                fetchSummary()
                      loadDisabled()
              }}
            >
              <Button>均价批量禁用</Button>
            </Popconfirm>
          </Space>
        </Card>
      )}

      {matchProgress && matchProgress.status === 'running' && (
        <Card>
          <Space direction="vertical" style={{ width: '100%' }} size={8}>
            <Row justify="space-between" align="middle">
              <Col>
                <Space>
                  <LoadingOutlined style={{ color: '#1677ff' }} />
                  <Text strong>正在匹配…</Text>
                  {matchProgress.total > 0 && (
                    <Text type="secondary">
                      {matchProgress.processed.toLocaleString()} / {matchProgress.total.toLocaleString()} 条
                    </Text>
                  )}
                </Space>
              </Col>
              <Col>
                <Space size={16}>
                  {matchProgress.rate != null && (
                    <Text type="secondary">速度 {matchProgress.rate} 条/秒</Text>
                  )}
                  {matchProgress.eta_seconds != null && matchProgress.eta_seconds > 0 && (
                    <Text type="secondary">
                      预计还需 {matchProgress.eta_seconds >= 60
                        ? `${Math.floor(matchProgress.eta_seconds / 60)} 分 ${matchProgress.eta_seconds % 60} 秒`
                        : `${matchProgress.eta_seconds} 秒`}
                    </Text>
                  )}
                  {matchProgress.matched > 0 && (
                    <Text style={{ color: '#3f8600' }}>已匹配 {matchProgress.matched.toLocaleString()} 条</Text>
                  )}
                </Space>
              </Col>
            </Row>
            <Progress
              percent={matchProgress.total > 0 ? Math.round(matchProgress.processed / matchProgress.total * 100) : 0}
              status="active"
              strokeColor={{ from: '#1677ff', to: '#52c41a' }}
            />
          </Space>
        </Card>
      )}

      {matchProgress && matchProgress.status === 'error' && (
        <Alert type="error" message={`匹配出错：${matchProgress.error}`} showIcon />
      )}

      {!isModelView && summary && (summary.total > 0 || (filteredData?.total ?? 0) > 0 || activeTab === 'filtered') && (
        <Card>
          <Row gutter={16}>
            <Col span={3}><Statistic title="总条数" value={summaryView?.total ?? 0} /></Col>
            <Col span={3}><Statistic title="精准匹配" value={preciseMatchedCount} valueStyle={{ color: '#389e0d' }} /></Col>
            <Col span={3}><Statistic title="其他自动匹配" value={otherAutoMatchedCount} valueStyle={{ color: '#3f8600' }} /></Col>
            <Col span={3}><Statistic title="URL映射待确认" value={summaryView?.text_only ?? 0} valueStyle={{ color: '#d48806' }} /></Col>
            <Col span={3}><Statistic title="待确认" value={summaryView?.pending ?? 0} valueStyle={{ color: '#d46b08' }} /></Col>
            <Col span={3}><Statistic title="已人工确认" value={summaryView?.confirmed ?? 0} valueStyle={{ color: '#1677ff' }} /></Col>
            <Col span={2}><Statistic title="已排除" value={summaryView?.excluded ?? 0} valueStyle={{ color: '#cf1322' }} /></Col>
            <Col span={2}><Statistic title="已忽略" value={summaryView?.ignored ?? 0} valueStyle={{ color: '#595959' }} /></Col>
            <Col span={2}><Statistic title="已禁用" value={summaryView?.disabled ?? 0} valueStyle={{ color: '#faad14' }} /></Col>
            <Col span={3}>
              <Statistic
                title="未识别品牌"
                value={summaryView?.unidentified_brand ?? 0}
                valueStyle={{ color: '#722ed1' }}
              />
            </Col>
            <Col span={3}>
              <Statistic
                title="匹配率"
                value={summaryView?.total ? Math.round(
                  ((summaryView.url_matched ?? 0) + summaryView.matched + summaryView.confirmed + (summaryView.ai_confirmed ?? 0)) / summaryView.total * 100
                ) : 0}
                suffix="%"
                valueStyle={{ color: '#3f8600' }}
              />
            </Col>
            <Col span={3}>
              <Statistic
                title={salesCount ? `已选销量（${salesCount}条）` : '筛选总销量'}
                value={salesLoading || !queuePage ? '—' : salesTotal ?? '—'}
                valueStyle={{ color: '#fa8c16' }}
              />
            </Col>
          </Row>
        </Card>
      )}

      {!isModelView && summary && (summary.total > 0 || (filteredData?.total ?? 0) > 0 || activeTab === 'filtered') && (
        <Card
          title={
            <Space>
              <span>任务复核工作台</span>
              <span style={{ fontSize: 12, color: '#8c8c8c' }}>
                待处理 {(summaryView?.text_only ?? 0) + (summaryView?.pending ?? 0) + (summaryView?.disputed ?? 0) + (summaryView?.model_pending ?? 0) + (summaryView?.attrs_pending ?? 0)} 条 · 已匹配/确认 {readyCount} 条 · 已排除 {summaryView?.excluded ?? 0} 条 · 已忽略 {summaryView?.ignored ?? 0} 条 · 干扰过滤 {filteredData?.total ?? 0} 条
              </span>
            </Space>
          }
          extra={
            <Space>
              <Button
                size="small"
                onClick={() => setInterventionModalOpen(true)}
                disabled={!selectedJob?.category_code && !selectedJob?.dispatch_category_code}
              >
                干扰项规则
              </Button>
              <Button
                size="small"
                loading={rerunningRules}
                onClick={handleRerunWithCurrentRules}
                disabled={!selectedJobId}
              >
                应用规则并重新处理当前任务
              </Button>
              {isPowerBankJob && (
                <Space size={4}>
                  <Switch
                    size="small"
                    checked={topBrandsOnly}
                    onChange={v => { setTopBrandsOnly(v); setPage(1); resetBatchSelection() }}
                  />
                  <Text style={{ fontSize: 12, color: '#8c8c8c' }}>仅看销量前40品牌</Text>
                </Space>
              )}
              <Select
                placeholder="品类筛选"
                allowClear
                style={{ width: 140 }}
                options={visibleCategoryOptions}
                onChange={v => { setCategoryName(v); setPage(1); resetBatchSelection() }}
              />
              <Select
                value={sortBy}
                style={{ width: 150 }}
                onChange={v => { setSortBy(v); setPage(1); resetBatchSelection() }}
                options={[
                  { value: 'default', label: '默认排序' },
                  { value: 'item_name_asc', label: '商品名称 A→Z' },
                  { value: 'item_name_desc', label: '商品名称 Z→A' },
                  { value: 'sales_qty_desc', label: '销量从高到低' },
                  { value: 'sales_qty_asc', label: '销量从低到高' },
                  { value: 'sales_amount_desc', label: '销售额从高到低' },
                  { value: 'sales_amount_asc', label: '销售额从低到高' },
                  { value: 'price_desc', label: '价格从高到低' },
                  { value: 'price_asc', label: '价格从低到高' },
                  { value: 'updated_at_desc', label: activeTab === 'filtered' ? '过滤时间从近到远' : '处理时间从近到远' },
                  { value: 'updated_at_asc', label: activeTab === 'filtered' ? '过滤时间从远到近' : '处理时间从远到近' },
                ]}
              />
              <Select
                aria-label="搜索字段"
                value={searchBy}
                onChange={next => {
                  setSearchBy(next)
                  setKeyword('')
                  setInputValue('')
                  setPage(1)
                  resetBatchSelection()
                }}
                style={{ width: 130 }}
                options={(activeTab === 'filtered'
                  ? (['item_name', 'item_id', 'brand_raw', 'matched_reason'] as SearchBy[])
                  : (['item_name', 'item_id', 'brand_raw', 'brand_code', 'shop_name', 'model_code', 'series'] as SearchBy[])
                ).map(value => ({ value, label: searchByLabelMap[value] }))}
              />
              <Input.Search
                placeholder={searchByPlaceholderMap[searchBy]}
                title="多个条件用空格、换行、逗号、分号或顿号分隔，匹配任一条件"
                allowClear
                style={{ width: 180 }}
                value={inputValue}
                onChange={e => setInputValue(e.target.value)}
                onPaste={e => {
                  const text = e.clipboardData.getData('text')
                  if (!/[\r\n\t]/.test(text)) return
                  e.preventDefault()
                  const input = e.target as HTMLInputElement
                  const start = input.selectionStart ?? inputValue.length
                  const end = input.selectionEnd ?? start
                  setInputValue(inputValue.slice(0, start) + text.replace(/\s+/g, ' ') + inputValue.slice(end))
                }}
                onSearch={v => { setInputValue(v); setKeyword(v); setPage(1); resetBatchSelection() }}
              />
              <Popover
                trigger="click"
                placement="bottomRight"
                content={
                  <Space direction="vertical" size={10} style={{ width: 248 }}>
                    <div>
                      <div style={{ marginBottom: 4, color: '#8c8c8c', fontSize: 12 }}>价格区间（元）</div>
                      <Space.Compact>
                        <InputNumber placeholder="下限" min={0} style={{ width: 104 }} value={priceMin ?? undefined} onChange={v => { setPriceMin(v ?? null); setPage(1); resetBatchSelection() }} />
                        <InputNumber placeholder="上限" min={0} style={{ width: 104 }} value={priceMax ?? undefined} onChange={v => { setPriceMax(v ?? null); setPage(1); resetBatchSelection() }} />
                      </Space.Compact>
                    </div>
                    <div>
                      <div style={{ marginBottom: 4, color: '#8c8c8c', fontSize: 12 }}>销量区间</div>
                      <Space.Compact>
                        <InputNumber placeholder="下限" min={0} style={{ width: 104 }} value={salesMin ?? undefined} onChange={v => { setSalesMin(v ?? null); setPage(1); resetBatchSelection() }} />
                        <InputNumber placeholder="上限" min={0} style={{ width: 104 }} value={salesMax ?? undefined} onChange={v => { setSalesMax(v ?? null); setPage(1); resetBatchSelection() }} />
                      </Space.Compact>
                    </div>
                    <Button size="small" onClick={() => { setPriceMin(null); setPriceMax(null); setSalesMin(null); setSalesMax(null); setPage(1); resetBatchSelection() }}>清空</Button>
                  </Space>
                }
              >
                <Badge dot={[priceMin, priceMax, salesMin, salesMax].some(v => v != null)}>
                  <Button size="small">高级筛选</Button>
                </Badge>
              </Popover>
            </Space>
          }
        >
          <Tabs
            activeKey={activeTab}
            onChange={key => {
              const nextTab = key as ReviewTabKey
              setActiveTab(nextTab)
              setReasonInput('')
              setReasonKeyword('')
              setPage(1)
              setCategoryName(undefined)
              setSortBy('default')
              setPriceMin(null)
              setPriceMax(null)
              setSalesMin(null)
              setSalesMax(null)
              setSelectedReviewId(null)
              setSelectedFilteredId(null)
              setReviewDetail(null)
              setFilteredDetail(null)
              setReviewReason('')
              resetBatchSelection()
              if ((nextTab === 'filtered' && ['brand_code', 'shop_name', 'model_code', 'series'].includes(searchBy)) || (nextTab !== 'filtered' && searchBy === 'matched_reason')) {
                setSearchBy('item_name')
                setKeyword('')
                setInputValue('')
              }
            }}
            items={queueTabs.map(tab => ({
              key: tab.key,
              label: (
                <span>
                  {tab.label}
                  {tab.count > 0 && (
                    <span style={{
                      marginLeft: 6, background: tab.color, color: '#fff',
                      borderRadius: 10, padding: '0 6px', fontSize: 11,
                    }}>
                      {tab.count}
                    </span>
                  )}
                </span>
              ),
              children: null,
            }))}
          />
          {activeTab === 'filtered' && (() => {
            const pageIds = archivePage?.items.map(item => item.id) ?? []
            const selectedOnPage = pageIds.filter(id => selectedFilteredIds.has(id))
            return (
              <Space wrap style={{ padding: '8px 12px', background: '#fafafa', marginBottom: 12 }}>
                <Text>过滤原因</Text>
                <Input.Search
                  aria-label="过滤原因关键词"
                  placeholder="输入过滤原因关键词"
                  value={reasonInput}
                  maxLength={500}
                  allowClear
                  enterButton="筛选"
                  style={{ width: 320 }}
                  onChange={e => {
                    setReasonInput(e.target.value)
                    if (!e.target.value) applyReasonFilter('')
                  }}
                  onSearch={applyReasonFilter}
                />
                <Checkbox
                  checked={pageIds.length > 0 && selectedOnPage.length === pageIds.length}
                  indeterminate={selectedOnPage.length > 0 && selectedOnPage.length < pageIds.length}
                  disabled={filteredLoading || filteredActionBusy || !pageIds.length}
                  onChange={e => setSelectedFilteredIds(current => {
                    const next = new Set(current)
                    pageIds.forEach(id => e.target.checked ? next.add(id) : next.delete(id))
                    return next
                  })}
                >全选当前页（{pageIds.length}）</Checkbox>
                <Text type="secondary">已勾选 {selectedFilteredIds.size} 条（可跨页，单次最多500条）</Text>
                <Popconfirm
                  key={filteredSelectionScope + ':' + [...selectedFilteredIds].join(',')}
                  title={`确认恢复选中的 ${selectedFilteredIds.size} 条干扰项？`}
                  description="恢复到当前任务并立即匹配，不会自动发布。已恢复或不存在的记录自动跳过。"
                  okText="确认批量恢复" cancelText="取消"
                  disabled={!selectedFilteredIds.size || filteredActionBusy}
                  onConfirm={() => handleFilteredAction([...selectedFilteredIds])}
                >
                  <Button type="primary" size="small" loading={filteredActionBusy}
                    disabled={!selectedFilteredIds.size || filteredLoading || selectedFilteredIds.size > 500}>批量恢复</Button>
                </Popconfirm>
                <Button size="small" disabled={!selectedFilteredIds.size || filteredActionBusy} onClick={() => setSelectedFilteredIds(new Set())}>清空勾选</Button>
              </Space>
            )
          })()}
          {selectedJobId && <AiConfirmAction visible={['pending', 'text_only', 'disputed'].includes(activeTab)}
            key={selectedJobId} jobId={selectedJobId} ids={[...selectedBatchIds]} crossPage={batchAllPages}
            selectPage={() => { setBatchAllPages(false); setSelectedBatchIds(new Set((reviewPage?.items ?? []).map((item: PendingItem) => item.id))) }}
            onDone={job => { void handleModelReviewChanged(job) }}
          />}
          {(activeTab === 'text_only' || activeTab === 'pending' || activeTab === 'ignored' || activeTab === 'unidentified_brand') && (() => {
            const items: PendingItem[] = reviewPage?.items ?? []
            const pageIds = items.map((item: PendingItem) => item.id)
            const selectedOnPage = pageIds.filter((id: number) => selectedBatchIds.has(id))
            const allChecked = pageIds.length > 0 && selectedOnPage.length === pageIds.length
            const someChecked = selectedOnPage.length > 0 && !allChecked
            const toggleAll = (checked: boolean) => {
              setBatchAllPages(false)
              const next = new Set(selectedBatchIds)
              if (checked) pageIds.forEach((id: number) => next.add(id))
              else pageIds.forEach((id: number) => next.delete(id))
              setSelectedBatchIds(next)
            }
            return (
              <div style={{ display: 'flex', alignItems: 'center', gap: 12, padding: '8px 12px', background: '#fafafa', border: '1px solid #f0f0f0', marginBottom: 12 }}>
                <Checkbox
                  checked={allChecked}
                  indeterminate={someChecked}
                  disabled={pageIds.length === 0}
                  onChange={e => toggleAll(e.target.checked)}
                >
                  全选当前页（{pageIds.length}）
                </Checkbox>
                <span style={{ color: '#8c8c8c', fontSize: 12 }}>
                  {batchAllPages
                    ? `已选择全部搜索结果 ${pendingData?.total ?? 0} 条`
                    : `已选当前页 ${selectedOnPage.length} / ${pageIds.length} 条`}
                </span>
                {activeTab === 'pending' && (
                  <Space size={6}>
                    <Switch
                      size="small"
                      checked={whiteLabelOnly}
                      onChange={checked => {
                        setWhiteLabelOnly(checked)
                        setPage(1)
                        resetBatchSelection()
                      }}
                    />
                    <Text style={{ fontSize: 12 }}>只看白牌建议</Text>
                    {whiteLabelOnly && (
                      <Text type="secondary" style={{ fontSize: 12 }}>
                        共 {pendingData?.total ?? 0} 条
                      </Text>
                    )}
                  </Space>
                )}
                <div style={{ flex: 1 }} />
                {activeTab === 'ignored' ? (
                  <Button
                    type="primary"
                    loading={batchRestoring}
                    disabled={batchAllPages ? (pendingData?.total ?? 0) === 0 : selectedBatchIds.size === 0}
                    onClick={handleBatchRestore}
                  >
                    一键恢复（{batchAllPages ? pendingData?.total ?? 0 : selectedBatchIds.size}）
                  </Button>
                ) : activeTab === 'unidentified_brand' ? (
                  <Button
                    type="primary"
                    loading={whiteLabelClassifying}
                    disabled={batchAllPages ? (pendingData?.total ?? 0) === 0 : selectedBatchIds.size === 0}
                    onClick={openWhiteLabelClassify}
                  >
                    批量归为白牌（{batchAllPages ? pendingData?.total ?? 0 : selectedBatchIds.size}）
                  </Button>
                ) : (
                  <>
                    <Button
                      danger
                      loading={batchExcluding}
                      disabled={batchAllPages ? (pendingData?.total ?? 0) === 0 : selectedBatchIds.size === 0}
                      onClick={handleBatchExclude}
                    >
                      一键排除（{batchAllPages ? pendingData?.total ?? 0 : selectedBatchIds.size}）
                    </Button>
                    <Button
                      type="primary"
                      loading={batchConfirming}
                      disabled={batchAllPages ? (pendingData?.total ?? 0) === 0 : selectedBatchIds.size === 0}
                      onClick={() => handleBatchConfirm()}
                    >
                      一键确认（{batchAllPages ? pendingData?.total ?? 0 : selectedBatchIds.size}）
                    </Button>
                    <Button
                      danger
                      loading={batchIgnoring}
                      disabled={batchAllPages ? (pendingData?.total ?? 0) === 0 : selectedBatchIds.size === 0}
                      onClick={handleBatchIgnore}
                    >
                      批量忽略（{batchAllPages ? pendingData?.total ?? 0 : selectedBatchIds.size}）
                    </Button>
                  </>
                )}
              </div>
            )
          })()}
          {(activeTab === 'text_only' || activeTab === 'pending' || activeTab === 'ignored' || activeTab === 'unidentified_brand') && reviewPage && (() => {
            const items: PendingItem[] = reviewPage.items ?? []
            const pageIds = items.map((item: PendingItem) => item.id)
            const allPageChecked = pageIds.length > 0 && pageIds.every((id: number) => selectedBatchIds.has(id))
            const hasMorePages = reviewPage.total > items.length
            if (!allPageChecked || !hasMorePages) return null
            return (
              <div style={{ padding: '6px 12px', background: '#fffbe6', border: '1px solid #ffe58f', marginBottom: 12, fontSize: 13 }}>
                {batchAllPages ? (
                  <>已选中全部 <b>{reviewPage.total}</b> 条搜索结果（含跨页） <Button type="link" size="small" onClick={() => setBatchAllPages(false)}>取消跨页选择</Button></>
                ) : (
                  <>已选中当前页 {pageIds.length} 条 · <Button type="link" size="small" onClick={() => setBatchAllPages(true)}>选择全部搜索结果的 {reviewPage.total} 条</Button></>
                )}
              </div>
            )
          })()}
          {activeTab === 'unidentified_brand' && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message={
                <span>
                  以下商品的品牌在系统中未能识别，建议先前往「规则管理 → 品牌写法库」补充写法后重新匹配，效率高于逐条人工确认。
                  <Button type="link" size="small" onClick={() => window.open('/rules', '_blank')}>前往规则管理 →</Button>
                </span>
              }
            />
          )}
          {activeTab === 'invalid_model' && (
            <Alert
              type="error"
              showIcon
              style={{ marginBottom: 12 }}
              message={
                <Space wrap>
                  <span>以下商品原先指定的型号已被删除（型号失效），发布时会漏掉这些记录，请重新指定正确型号。</span>
                  <Button size="small" danger onClick={openInvalidModelModal}>批量重新指定型号</Button>
                </Space>
              }
            />
          )}
          <Row gutter={16} align="top">
            <Col span={9}>
              <Card
                size="small"
                title={`${currentQueueTitle}队列`}
                bodyStyle={{
                  padding: 0,
                  height: 'calc(100vh - 220px)',
                  minHeight: 480,
                  overflowY: 'auto',
                }}
              >
                {activeTab === 'filtered' ? (
                  <List
                    loading={filteredLoading}
                    dataSource={archivePage?.items ?? []}
                    locale={{ emptyText: '当前暂无干扰项过滤记录' }}
                    pagination={{
                      current: page,
                      pageSize: 20,
                      total: filteredData?.total ?? 0,
                      onChange: setPage,
                      size: 'small',
                      showSizeChanger: false,
                    }}
                    renderItem={(item: FilteredItemOut) => (
                      <List.Item
                        data-filtered-id={item.id}
                        onClick={() => { setSelectedFilteredId(item.id); setFilteredDetail(item) }}
                        style={{
                          cursor: 'pointer',
                          padding: '10px 12px',
                          background: selectedFilteredId === item.id ? '#fff7e6' : undefined,
                        }}
                      >
                        <Checkbox
                          aria-label={`勾选干扰项 ${item.item_name || item.id}`}
                          style={{ marginRight: 8, alignSelf: 'flex-start' }}
                          checked={selectedFilteredIds.has(item.id)}
                          disabled={filteredActionBusy || filteredLoading}
                          onClick={e => e.stopPropagation()}
                          onChange={e => setSelectedFilteredIds(current => {
                            const next = new Set(current)
                            if (e.target.checked) next.add(item.id)
                            else next.delete(item.id)
                            return next
                          })}
                        />
                        <List.Item.Meta
                          title={
                            <div>
                            <Text strong style={{ display: 'block', wordBreak: 'break-all', lineHeight: '20px' }}>{item.item_name || '-'}</Text>
                            {translatedName(item.item_name, item.country_code)}
                          </div>
                          }
                          description={
                            <Space direction="vertical" size={4} style={{ width: '100%' }}>
                              <Space wrap size={4}>
                                <Tag color="orange">干扰过滤</Tag>
                                {item.country_code && <Tag color="purple">{countryName(item.country_code)}</Tag>}
                                <Tag color="blue">{item.brand_raw || '无原品牌'}</Tag>
                                {item.item_url && <Tag icon={<LinkOutlined />} color="green">有链接</Tag>}
                              </Space>
                              <Text type="secondary" style={{ fontSize: 12 }}>
                                销量 {formatNumber(item.sales_qty)}
                              </Text>
                            </Space>
                          }
                        />
                      </List.Item>
                    )}
                  />
                ) : (
                  <List
                    loading={pendingLoading}
                    dataSource={reviewPage?.items ?? []}
                    locale={{ emptyText: '当前队列暂无数据' }}
                    pagination={{
                      current: page,
                      pageSize: 20,
                      total: pendingData?.total ?? 0,
                      onChange: (p: number) => { setPage(p) },
                      size: 'small',
                      showSizeChanger: false,
                    }}
                    renderItem={(item: PendingItem) => {
                      const showCheckbox = activeTab === 'text_only' || activeTab === 'pending' || activeTab === 'disputed' || activeTab === 'ignored' || activeTab === 'unidentified_brand'
                      const candValidation = isCandidateValidForBatch(item)
                      const checked = selectedBatchIds.has(item.id)
                      const checkboxTip = activeTab === 'unidentified_brand'
                        ? '可勾选后批量归为白牌'
                        : activeTab === 'ignored' || candValidation.ok
                          ? ''
                          : `${candValidation.reason}；仍可勾选后批量忽略`
                      return (
                        <List.Item
                          data-review-id={item.id}
                          onClick={() => setSelectedReviewId(item.id)}
                          style={{
                            cursor: 'pointer',
                            padding: '10px 12px',
                            background: selectedReviewId === item.id ? '#e6f4ff' : undefined,
                          }}
                        >
                          {showCheckbox && (
                            <Tooltip title={checkboxTip}>
                              <Checkbox
                                style={{ marginRight: 8, marginTop: 4, alignSelf: 'flex-start' }}
                                checked={checked}
                                onClick={e => e.stopPropagation()}
                                onChange={e => {
                                  setBatchAllPages(false)
                                  const next = new Set(selectedBatchIds)
                                  if (e.target.checked) next.add(item.id)
                                  else next.delete(item.id)
                                  setSelectedBatchIds(next)
                                }}
                              />
                            </Tooltip>
                          )}
                          <List.Item.Meta
                            title={
                              <div>
                                <Text strong style={{ display: 'block', wordBreak: 'break-all', lineHeight: '20px' }}>{item.item_name || '-'}</Text>
                                {translatedName(item.item_name, item.country_code)}
                              </div>
                            }
                            description={
                              <Space direction="vertical" size={4} style={{ width: '100%' }}>
                                <Space wrap size={4}>
                                  <Tag>{item.category_name || '未归类'}</Tag>
                                  {item.country_code && <Tag color="purple">{countryName(item.country_code)}</Tag>}
                                  <Tag color="blue">{item.brand_raw || '无原品牌'}</Tag>
                                  {(() => {
                                    const wl = (item.candidates ?? []).find(c => c.match_source === 'white_label')
                                    if (!wl) return null
                                    return <Tag color="gold">建议: {wl.model_name || wl.model_code || '未分类'}</Tag>
                                  })()}
                                  {activeTab === 'ignored' && <Tag color="default">已忽略</Tag>}
                                  {renderMatchSource(item.match_source)}
                                  {item.item_url && <Tag icon={<LinkOutlined />} color="green">有链接</Tag>}
                                </Space>
                                <Text type="secondary" style={{ fontSize: 12 }}>
                                  销量 {formatNumber(item.sales_qty)}{item.dispute_reason ? ` · ${item.dispute_reason}` : ''}
                                </Text>
                              </Space>
                            }
                          />
                        </List.Item>
                      )
                    }}
                  />
                )}
              </Card>
            </Col>
            <Col span={15}>
              <Card
                size="small"
                title={activeTab === 'filtered' ? '干扰项详情' : '详情处理'}
                loading={activeTab === 'filtered' ? filteredLoading : reviewDetailLoading}
                bodyStyle={{
                  height: 'calc(100vh - 220px)',
                  minHeight: 480,
                  overflowY: 'auto',
                }}
                extra={activeTab === 'filtered'
                  ? (filteredDetail ? (
                    <Space>
                      <Tag color="orange">干扰过滤</Tag>
                      <Popconfirm
                        key={`exclude-${filteredDetail.id}`}
                        title="确认排除此干扰项？"
                        description="移入当前任务的已排除队列，并按现有规则保存排除记录供后续同品类任务沿用；可在已排除队列撤销。不会自动发布。"
                        okText="确认排除" cancelText="取消"
                        onConfirm={() => handleFilteredAction([filteredDetail.id], true)}
                        disabled={filteredActionBusy || filteredLoading}
                      >
                        <Button danger size="small" icon={<StopOutlined />} disabled={filteredActionBusy || filteredLoading}>排除</Button>
                      </Popconfirm>
                      <Popconfirm
                        key={filteredDetail.id}
                        title="确认恢复此干扰项？"
                        description="恢复后立即匹配此商品，进入当前任务的对应复核队列，不会自动发布。"
                        okText="恢复/放行"
                        cancelText="取消"
                        onConfirm={() => handleRecoverFilteredItem(filteredDetail)}
                      >
                        <Button size="small" type="primary" disabled={filteredActionBusy} loading={recoveringFilteredIds.has(filteredDetail.id) || filteredLoading}>恢复/放行</Button>
                      </Popconfirm>
                      {filteredDetail.item_url ? <a href={filteredDetail.item_url} target="_blank" rel="noreferrer"><LinkOutlined /> 打开商品</a> : null}
                    </Space>
                  ) : null)
                  : (reviewDetail ? (
                    <Space>
                      {activeTab === 'ignored' ? (
                        <Tag color="default">已忽略（本次任务不处理）</Tag>
                      ) : (
                        <>
                          {!['disputed', 'excluded'].includes(reviewDetail.match_status) && (
                            <Button
                              size="small"
                              disabled={reviewDetailLoading || confirmingIds.has(reviewDetail.id)}
                              onClick={() => {
                                setDisputeTarget({ id: reviewDetail.id, jobId: reviewDetail.clean_job_id, title: reviewDetail.item_name || '当前商品' })
                                setDisputeReason('')
                                setDisputeError('')
                              }}
                            >暂存争议</Button>
                          )}
                          <Button
                            size="small"
                            danger
                            icon={<StopOutlined />}
                            loading={confirmingIds.has(reviewDetail.id)}
                            onClick={() => handleExclude(reviewDetail.id)}
                          >排除</Button>
                          <Popconfirm
                            title="确认忽略此条数据？"
                            description="仅对本次任务生效；可从已忽略恢复，并随任务导出到「已忽略」Sheet。已发布的任务需重新发布以更新分析库。"
                            okText="忽略"
                            cancelText="取消"
                            onConfirm={() => handleIgnore(reviewDetail.id)}
                          >
                            <Button
                              size="small"
                              icon={<StopOutlined />}
                              loading={confirmingIds.has(reviewDetail.id)}
                            >忽略</Button>
                          </Popconfirm>
                        </>
                      )}
                      {reviewDetail.revertible ? (
                        <Popconfirm
                          title={activeTab === 'ignored' ? '恢复此条数据参与处理？' : '撤销此条操作？'}
                          description={activeTab === 'ignored'
                            ? '恢复后会回到操作前状态，并重新进入匹配/复核流程。'
                            : '将回到操作前的状态；已同步到 URL 映射库的确认记录不会自动回滚。'}
                          okText={activeTab === 'ignored' ? '恢复处理' : '撤销'}
                          cancelText="取消"
                          onConfirm={() => handleRevert(reviewDetail.id)}
                        >
                          <Button
                            size="small"
                            icon={<UndoOutlined />}
                            loading={confirmingIds.has(reviewDetail.id)}
                          >{activeTab === 'ignored' ? '恢复处理' : '撤销'}</Button>
                        </Popconfirm>
                      ) : null}
                      {activeTab !== 'ignored' && (
                        <Button
                          size="small"
                          icon={<SwapOutlined />}
                          onClick={openTransferModal}
                        >转移到其他任务</Button>
                      )}
                      {activeTab !== 'ignored' && (
                        <Button size="small" onClick={() => refreshReviewWorkbench(reviewDetail.id)}>继续下一条</Button>
                      )}
                      {reviewDetail.item_url ? <a href={reviewDetail.item_url} target="_blank" rel="noreferrer"><LinkOutlined /> 打开商品</a> : null}
                    </Space>
                  ) : null)}
              >
                {activeTab === 'filtered' ? (
                  !filteredDetail ? (
                    <Empty description="请选择左侧干扰项记录" />
                  ) : (
                    <Space direction="vertical" size={12} style={{ width: '100%' }}>
                      {filteredDetail.item_image ? (
                        <div style={{ width: 300, margin: '0 auto', border: '1px solid #f0f0f0', borderRadius: 8, background: '#fafafa', padding: 8, textAlign: 'center' }}>
                          <HoverZoomImage src={filteredDetail.item_image} />
                        </div>
                      ) : null}
                      <Descriptions size="small" column={2} bordered>
                        <Descriptions.Item label="商品名称" span={2}>
                          <Space direction="vertical" size={2} style={{ width: '100%' }}>
                            <span>{filteredDetail.item_name || '-'}</span>
                            {translatedName(filteredDetail.item_name, filteredDetail.country_code)}
                          </Space>
                        </Descriptions.Item>
                        <Descriptions.Item label="原品牌">{filteredDetail.brand_raw || '-'}</Descriptions.Item>
                        <Descriptions.Item label="店铺">{filteredDetail.shop_name || '-'}</Descriptions.Item>
                        <Descriptions.Item label="平台">{filteredDetail.platform || '-'}</Descriptions.Item>
                        <Descriptions.Item label="商品ID">{filteredDetail.item_id || '-'}</Descriptions.Item>
                        <Descriptions.Item label="国家">{countryName(filteredDetail.country_code)}</Descriptions.Item>
                      <Descriptions.Item label="采用汇率">{rateDescription(filteredDetail)}</Descriptions.Item>
                        <Descriptions.Item label="价格">{(filteredDetail.price == null ? productPriceText(filteredDetail.price_raw) : null) || formatCurrencyAmount(filteredDetail, 'price', displayCurrency, rateMap)}</Descriptions.Item>
                        <Descriptions.Item label="销量">{formatNumber(filteredDetail.sales_qty)}</Descriptions.Item>
                        <Descriptions.Item label="销售额">{formatCurrencyAmount(filteredDetail, 'sales_amount', displayCurrency, rateMap)}</Descriptions.Item>
                        <Descriptions.Item label="过滤时间">{filteredDetail.created_at || '-'}</Descriptions.Item>
                        <Descriptions.Item label="命中规则">{filteredDetail.intervention_rule_name || '-'}</Descriptions.Item>
                        <Descriptions.Item label="命中关键词" span={2}><FilteredText key={`${filteredDetail.id}-keyword`} value={filteredDetail.matched_keyword} /></Descriptions.Item>
                        <Descriptions.Item label="过滤原因" span={2}><FilteredText key={`${filteredDetail.id}-reason`} value={filteredDetail.matched_reason} /></Descriptions.Item>
                      </Descriptions>

                      <Alert
                        type="warning"
                        showIcon
                        message="恢复后立即匹配此商品，可在已匹配、待确认或未识别品牌等对应复核队列查看，无需重新处理整个任务；不会自动发布。"
                      />


                    </Space>
                  )
                ) : !reviewDetail ? (
                  <Empty description="请选择左侧复核商品" />
                ) : (
                  <Space direction="vertical" size={12} style={{ width: '100%' }}>
                    {reviewDetail.match_status === 'disputed' && <Alert type="warning" showIcon message="争议原因"
                      description={<><div style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{reviewDetail.dispute_reason || reviewDetail.review_note || '历史记录未填写原因'}</div><div>核实后可选用正确型号继续处理，或排除、忽略；误操作可撤销。</div></>} />}
                    {reviewDetail.matched_by === 'llm' && reviewDetail.review_note && <Alert
                      type="info" showIcon message="模型确认依据" description={reviewDetail.review_note} />}
                    {isModelReviewCategory(reviewDetail.category_code) && <Alert showIcon type={reviewDetail.attributes_complete === false ? 'warning' : 'info'}
                      message={reviewDetail.attributes_complete === false ? `型号属性待补：${reviewDetail.missing_required_specs?.join('、')}` : '选用属性完整的型号后可直接人工确认'}
                      action={<Button size="small" onClick={() => selectedJobId && navigate(modelReviewUrl(selectedJobId,
                        reviewDetail.match_status === 'attrs_pending' ? 'attrs_pending' : reviewDetail.match_status === 'model_pending' ? 'model_pending' : 'all'))}>只补型号 / 补属性</Button>} />}
                    {reviewDetail.item_image ? (
                      <div style={{ width: 300, margin: '0 auto', border: '1px solid #f0f0f0', borderRadius: 8, background: '#fafafa', padding: 8, textAlign: 'center' }}>
                        <HoverZoomImage src={reviewDetail.item_image} />
                      </div>
                    ) : null}
                    <Descriptions size="small" column={2} bordered>
                      <Descriptions.Item label="商品名称" span={2}>
                        <Space direction="vertical" size={2} style={{ width: '100%' }}>
                          <span>{reviewDetail.item_name || '-'}</span>
                          {translatedName(reviewDetail.item_name, reviewDetail.country_code)}
                        </Space>
                      </Descriptions.Item>
                      <Descriptions.Item label="商品ID">
                        {reviewDetail.item_id
                          ? <Text copyable>{reviewDetail.item_id}</Text>
                          : '-'}
                      </Descriptions.Item>
                      <Descriptions.Item label="原品牌">{reviewDetail.brand_raw || '-'}</Descriptions.Item>
                      <Descriptions.Item label="处理状态">
                        <Tag color={reviewDetail.match_status === 'ignored' ? 'default' : 'blue'}>
                          {reviewDetail.match_status === 'ignored' ? '已忽略' : reviewDetail.match_status === 'model_pending' ? '机型待核对' : reviewDetail.match_status === 'attrs_pending' ? '待补属性' : reviewDetail.match_status || '待处理'}
                        </Tag>
                      </Descriptions.Item>
                      <Descriptions.Item label="店铺">{reviewDetail.shop_name || '-'}</Descriptions.Item>
                      <Descriptions.Item label="入库品牌">{reviewDetail.manual_brand_code || reviewDetail.brand_code || reviewDetail.brand_std || reviewDetail.brand_raw || '-'}</Descriptions.Item>
                      <Descriptions.Item label="当前型号">
                        <Space wrap>
                          {(() => {
                            const brand = !isPlaceholderCode(reviewDetail.brand_code) ? `[${reviewDetail.brand_code}]` : ''
                            const seriesVal = (reviewDetail.series ?? '').trim()
                            const series = seriesVal ? `[${seriesVal}]` : ''
                            const modelVal = (reviewDetail.model_code ?? '').trim()
                            const model = modelVal && !isPlaceholderCode(modelVal) && !/^-+$/.test(modelVal) ? modelVal : ''
                            const parts = [brand, series, model].filter(Boolean)
                            return parts.length ? <Text code>{parts.join(' ')}</Text> : <Text type="secondary">-</Text>
                          })()}
                          <Select
                            showSearch
                            placeholder="搜索/选择其他型号确认"
                            disabled={confirmingIds.has(reviewDetail.id)}
                            style={{ minWidth: 220, maxWidth: '100%' }}
                            popupMatchSelectWidth={560}
                            dropdownStyle={{ maxWidth: 'calc(100vw - 32px)' }}
                            virtual
                            listHeight={320}
                            optionRender={option => <span style={{ whiteSpace: 'normal', overflowWrap: 'anywhere' }}>{option.label}</span>}
                            allowClear
                            searchValue={modelSearchValue}
                            onSearch={setModelSearchValue}
                            filterOption={(input, option) => (option?.searchText || '').includes(input.trim().toLocaleLowerCase())}
                            onDropdownVisibleChange={open => {
                              if (open) void handleModelSearch()
                              else {
                                modelSearchSeqRef.current += 1
                                setModelSearchValue('')
                                setModelSearchLoading(false)
                              }
                            }}
                            loading={modelSearchLoading}
                            options={modelSelectOptions}
                            value={selectedModels[reviewDetail.id]}
                            onChange={v => {
                              if (v) {
                                void handleSelectOtherModel(reviewDetail.id, v)
                              } else {
                                setSelectedModels(prev => {
                                  const next = { ...prev }
                                  delete next[reviewDetail.id]
                                  return next
                                })
                              }
                            }}
                          />
                          <Button size="small" icon={<PlusOutlined />} onClick={() => { setCreateModelContext('review'); setCreateModelOpen(true) }}>
                            新建型号
                          </Button>
                        </Space>
                      </Descriptions.Item>
                      <Descriptions.Item label="国家">{countryName(reviewDetail.country_code)}</Descriptions.Item>
                      <Descriptions.Item label="采用汇率">{rateDescription(reviewDetail)}</Descriptions.Item>
                      <Descriptions.Item label="价格">{(reviewDetail.price == null ? productPriceText(reviewDetail.price_raw) : null) || formatCurrencyAmount(reviewDetail, 'price', displayCurrency, rateMap)}</Descriptions.Item>
                      <Descriptions.Item label="销量">{formatNumber(reviewDetail.sales_qty)}</Descriptions.Item>
                      <Descriptions.Item label="销售额">{formatCurrencyAmount(reviewDetail, 'sales_amount', displayCurrency, rateMap)}</Descriptions.Item>
                      {(reviewDetail.custom_fields ?? []).map(field => (
                        <Descriptions.Item key={field.field_key} label={field.field_label}>
                          {renderCustomFieldValue(field)}
                        </Descriptions.Item>
                      ))}
                    </Descriptions>

                    <Card size="small" title="候选型号" bodyStyle={{ padding: 8 }}>
                      {(reviewDetail.candidates ?? []).length === 0 ? <Text type="secondary">暂无候选型号</Text> : (
                        <List
                          size="small"
                          dataSource={reviewDetail.candidates}
                          renderItem={(candidate: MatchCandidateOut) => (
                            <List.Item
                              actions={[
                                <Button
                                  size="small"
                                  type={candidate.rank === 1 ? 'primary' : 'default'}
                                  loading={confirmingIds.has(reviewDetail.id)}
                                  onClick={() => handleSelectCandidate(reviewDetail.id, candidate.model_id)}
                                >选用</Button>,
                              ]}
                            >
                              <Space>
                                <Tag color={candidate.rank === 1 ? 'blue' : 'default'}>#{candidate.rank}</Tag>
                                <Text code>{(() => {
                                  const brandVal = (candidate.brand_code ?? '').trim()
                                  const brand = !isPlaceholderCode(brandVal) ? `[${brandVal}]` : ''
                                  const seriesVal = (candidate.series ?? '').trim()
                                  const series = seriesVal ? `[${seriesVal}]` : ''
                                  const modelName = (candidate.model_name ?? '').trim()
                                  const modelVal = (candidate.model_code ?? '').trim()
                                  const model = candidate.match_source === 'white_label' && modelName
                                    ? modelName
                                    : (modelVal && !isPlaceholderCode(modelVal) && !/^-+$/.test(modelVal) ? modelVal : '')
                                  return [brand, series, model].filter(Boolean).join(' ') || '-'
                                })()}</Text>
                                {renderMatchSource(candidate.match_source)}
                                <Text type="secondary">分数 {candidate.score}</Text>
                              </Space>
                            </List.Item>
                          )}
                        />
                      )}
                    </Card>

                    <SameTitleBatchActions
                      detail={reviewDetail}
                      selectedModelId={selectedModels[reviewDetail.id]}
                      reason={reviewReason.trim() || undefined}
                      onDone={() => {
                        // Same-title actions can also move checked rows on other pages.
                        if (reviewLocationRef.current === reviewLocationKey) resetBatchSelection()
                        void refreshReviewWorkbench(reviewDetail.id)
                      }}
                    />

                    <AttributeInsightCard detail={reviewDetail} />
                  </Space>
                )}
              </Card>
            </Col>
          </Row>
        </Card>
      )}

      <Modal
        title="转移到其他清洗任务"
        open={transferModalOpen}
        onOk={handleTransferSubmit}
        onCancel={() => setTransferModalOpen(false)}
        okText="确认转移"
        cancelText="取消"
        okButtonProps={{ disabled: !transferTargetId, loading: transferSubmitting }}
        width={560}
      >
        {reviewDetail ? (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Descriptions size="small" column={1} bordered>
              <Descriptions.Item label="商品名称">
                <Space direction="vertical" size={2}>
                  <span>{reviewDetail.item_name || '-'}</span>
                  {translatedName(reviewDetail.item_name, reviewDetail.country_code)}
                </Space>
              </Descriptions.Item>
              <Descriptions.Item label="原品牌">{reviewDetail.brand_raw || '-'}</Descriptions.Item>
              <Descriptions.Item label="国家">{countryName(reviewDetail.country_code)}</Descriptions.Item>
                      <Descriptions.Item label="采用汇率">{rateDescription(reviewDetail)}</Descriptions.Item>
              <Descriptions.Item label="价格">
                {(reviewDetail.price == null ? productPriceText(reviewDetail.price_raw) : null) || formatCurrencyAmount(reviewDetail, 'price', displayCurrency, rateMap)}
              </Descriptions.Item>
              <Descriptions.Item label="商品ID">{reviewDetail.item_id || '-'}</Descriptions.Item>
              <Descriptions.Item label="当前任务">
                #{reviewDetail.clean_job_id}
              </Descriptions.Item>
            </Descriptions>

            <div>
              <div style={{ marginBottom: 4 }}>目标任务</div>
              <Row gutter={8} style={{ marginBottom: 8 }}>
                <Col span={8}>
                  <Select
                    allowClear
                    placeholder="品类"
                    style={{ width: '100%' }}
                    value={transferCategoryFilter}
                    options={transferCategoryOptions}
                    showSearch
                    optionFilterProp="label"
                    onChange={value => setTransferCategoryFilter(value)}
                  />
                </Col>
                <Col span={8}>
                  <Select
                    allowClear
                    placeholder="平台"
                    style={{ width: '100%' }}
                    value={transferPlatformFilter}
                    options={transferPlatformOptions}
                    onChange={value => setTransferPlatformFilter(value)}
                  />
                </Col>
                <Col span={8}>
                  <Select
                    allowClear
                    placeholder="月度"
                    style={{ width: '100%' }}
                    value={transferMonthFilter}
                    options={transferMonthOptions}
                    onChange={value => setTransferMonthFilter(value)}
                  />
                </Col>
              </Row>
              <Select
                showSearch
                filterOption={false}
                placeholder="按任务名 / 品类 / 平台搜索"
                style={{ width: '100%' }}
                value={transferTargetId}
                onSearch={doSearchCleanTasks}
                onChange={setTransferTargetId}
                loading={transferSearching}
                options={filteredTransferOptions.map(o => ({
                  value: o.id,
                  label: o.display_name
                    ? `${o.display_name} (#${o.id})`
                    : `[${o.category_code || '-'}] · [${o.platform || '-'}] · [${o.month ?? '-'}] · ${o.task_name || '未命名'} (#${o.id})`,
                }))}
                notFoundContent={transferSearching ? '搜索中...' : '暂无匹配任务'}
              />
            </div>

            <Alert
              type="warning"
              showIcon
              message="转移后会按目标任务品类重新跑匹配，本条状态重置为「待处理」；转移操作不可撤销，且不会自动回滚 URL 映射库。"
            />

            {transferError ? (
              <Alert type="error" showIcon message={transferError} />
            ) : null}
          </Space>
        ) : null}
      </Modal>

      {!isModelView && summary && (summary.disabled ?? 0) > 0 && (
        <Card title={`禁用列表（${disabledTotal} 条）`}>
          <Table
            loading={disabledLoading}
            dataSource={disabledItems}
            rowKey="id"
            size="small"
            pagination={{
              current: disabledPage,
              total: disabledTotal,
              pageSize: 20,
              onChange: (p) => loadDisabled(p),
              showTotal: t => `共 ${t} 条`,
            }}
            columns={[
              { title: '商品名称', dataIndex: 'item_name', ellipsis: true },
              { title: '原始品牌', dataIndex: 'brand_raw', width: 120 },
              { title: '匹配状态', dataIndex: 'match_status', width: 100 },
              {
                title: '禁用原因', dataIndex: 'disable_reason', width: 120,
                render: (v: string | null) => v ? <Tag color="orange">{v}</Tag> : '-'
              },
              {
                title: '操作', width: 80, fixed: 'right' as const,
                render: (_: unknown, record: DisabledItem) => (
                  <Popconfirm
                    title="确认启用此条数据？"
                    onConfirm={async () => {
                      await enableMatch(record.id)
                      message.success('已启用')
                      loadDisabled(disabledPage)
                      fetchSummary()
                    }}
                  >
                    <Button size="small" type="link">启用</Button>
                  </Popconfirm>
                ),
              },
            ]}
          />
        </Card>
      )}

      {!isModelView && summary && summary.total === 0 && (filteredData?.total ?? 0) === 0 && activeTab !== 'filtered' && (
        <Card>
          <Text type="secondary">该任务暂无匹配结果，请稍后刷新；如任务失败，可使用「重新匹配」。</Text>
        </Card>
      )}

      {!isModelView && summary && summary.total > 0 && reviewTodoCount(summary) === 0 && (
        <Card>
          <Text type="secondary">暂无待确认条目，可点击「发布到分析库」发布已匹配结果。</Text>
        </Card>
      )}

      {publishJobs.length > 0 && (
        <Card title="发布历史">
          <Table
            dataSource={publishJobs}
            columns={publishColumns}
            rowKey="id"
            size="small"
            pagination={false}
          />
        </Card>
      )}

      <InterventionRuleModal
        open={interventionModalOpen}
        categoryCode={selectedJob?.category_code || selectedJob?.dispatch_category_code || null}
        detail={reviewDetail}
        onClose={() => setInterventionModalOpen(false)}
        onRulesChanged={() => {}}
      />

      <Modal
        open={batchConfirmModalOpen}
        title={`将确认 ${batchConfirmProcessCount} 条到所选型号`}
        width={560}
        okText="确认并更新映射"
        cancelText="取消"
        confirmLoading={batchConfirming}
        onOk={submitBatchConfirm}
        onCancel={() => setBatchConfirmModalOpen(false)}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Alert
            type="warning"
            showIcon
            message="本次记录将统一确认到下方选择的型号，按各记录实际月份更新对应的商品链接映射。"
            description="只更新各记录实际月份对应版本；其他月份的映射及其他任务中已有的确认结果不会自动修改。"
          />
          <div style={{ whiteSpace: 'pre-wrap' }}>
            <div>当前候选型号分布：</div>
            <div>{batchConfirmDistributionLines.join('\n') || '  · （无）'}</div>
            {batchConfirmTruncatedNote && <div style={{ color: '#d48806' }}>{batchConfirmTruncatedNote}</div>}
          </div>
          <Space.Compact style={{ width: '100%' }}>
            <Select
              showSearch
              allowClear
              value={batchModelId ?? undefined}
              placeholder="搜索并选择确认型号"
              style={{ flex: 1 }}
              filterOption={(input, option) => (option?.searchText ?? '').includes(input.trim().toLocaleLowerCase())}
              onDropdownVisibleChange={open => { if (open) void handleBatchModelSearch() }}
              onChange={(value) => setBatchModelId(value ?? null)}
              loading={batchModelSearchLoading}
              options={batchModelSelectOptions}
            />
            <Button icon={<PlusOutlined />} onClick={() => { setCreateModelContext('batch'); setCreateModelOpen(true) }}>
              新建型号
            </Button>
          </Space.Compact>
        </Space>
      </Modal>

      <Modal
        open={whiteLabelClassifyOpen}
        title={`将 ${batchAllPages ? pendingData?.total ?? 0 : selectedBatchIds.size} 条归为白牌`}
        width={520}
        okText="确认归为白牌"
        cancelText="取消"
        confirmLoading={whiteLabelClassifying}
        onOk={submitWhiteLabelClassify}
        onCancel={() => setWhiteLabelClassifyOpen(false)}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Alert
            type="info"
            showIcon
            message="这是人工归类：仅对确认属于白牌/公模的商品使用，系统不会自动判断品牌。"
          />
          <Select
            showSearch
            allowClear
            value={whiteLabelClassifyModelId ?? undefined}
            placeholder="选择白牌类型"
            style={{ width: '100%' }}
            optionFilterProp="label"
            onChange={v => setWhiteLabelClassifyModelId(v ?? null)}
            options={whiteLabelClassifyModels.map(m => ({
              value: m.id,
              label: `${m.brand_code ? `[${m.brand_code}] ` : ''}${m.model_name || m.model_code || '未分类'}`,
            }))}
          />
          <Text type="secondary">
            确认后会写 URL 映射，后续同链接会优先复用本次结果。
          </Text>
        </Space>
      </Modal>

      <Modal
        open={invalidModelModalOpen}
        title={`将 ${summary?.invalid_model ?? 0} 条型号失效记录重新指定到所选型号`}
        width={560}
        okText="确认"
        cancelText="取消"
        confirmLoading={invalidModelReassigning}
        onOk={submitInvalidModelReassign}
        onCancel={() => setInvalidModelModalOpen(false)}
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Alert
            type="error"
            showIcon
            message="这些记录原先指定的型号已被删除。此处会统一重新指定到下方选择的型号，并重新确认。"
          />
          <Space.Compact style={{ width: '100%' }}>
            <Select
              showSearch
              allowClear
              value={batchModelId ?? undefined}
              placeholder="搜索并选择要指定的型号"
              style={{ flex: 1 }}
              filterOption={(input, option) => (option?.searchText ?? '').includes(input.trim().toLocaleLowerCase())}
              onDropdownVisibleChange={open => { if (open) void handleBatchModelSearch() }}
              onChange={(value) => setBatchModelId(value ?? null)}
              loading={batchModelSearchLoading}
              options={batchModelSelectOptions}
            />
            <Button icon={<PlusOutlined />} onClick={() => { setCreateModelContext('batch'); setCreateModelOpen(true) }}>
              新建型号
            </Button>
          </Space.Compact>
        </Space>
      </Modal>

      <CreateModelModal
        allowDeferredSpecs={isModelReviewCategory(createModelContext === 'batch' ? batchModelCategory : reviewDetail?.category_code)}
        open={createModelOpen}
        onCancel={closeCreateModelModal}
        onCreated={handleCreatedModel}
        defaultCategoryCode={createModelContext === 'batch' ? batchModelCategory || null : reviewDetail?.category_code ?? null}
        defaultCategoryName={createModelContext === 'batch' ? null : reviewDetail?.category_name ?? null}
        brandSuggestion={createModelContext === 'batch' ? null : reviewDetail?.brand_raw ?? null}
        productImage={createModelContext === 'batch' ? null : reviewDetail?.item_image ?? null}
        productName={createModelContext === 'batch' ? null : reviewDetail?.item_name ?? null}
        productBrand={createModelContext === 'batch' ? null : reviewDetail?.brand_raw ?? null}
        productUrl={createModelContext === 'batch' ? null : reviewDetail?.item_url ?? null}
      />

      <ProgressModal
        visible={exportProgressVisible}
        title="正在导出数据..."
        progress={exportProgress}
        errorMsg={exportError}
      />
    </Space>
  )
}
