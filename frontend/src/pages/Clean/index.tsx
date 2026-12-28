import { formatWeek, parseWeekScope } from '../../utils/dataPeriod'
import { formatCurrencyAmount, rateDescription } from '../../utils/currency'
import DataPeriodFilter from '../../components/DataPeriodFilter'
import { useEffect, useMemo, useRef, useState } from 'react'
import type { Key } from 'react'
import {
  Card, Button, Table, Tag, Modal, Row, Col, Alert,
  Space, Statistic, Select, message, Tabs, Popconfirm, Input, InputNumber, Typography, Upload
} from 'antd'
import type { UploadFile } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { EyeOutlined, AimOutlined, CheckCircleFilled, DeleteOutlined, LineChartOutlined, FileSearchOutlined, TagsOutlined, InboxOutlined, UploadOutlined, DownloadOutlined } from '@ant-design/icons'
import { useRequest } from 'ahooks'
import { useNavigate, useSearchParams } from 'react-router-dom'
import {
  deleteCleanJob,
  getCleanMonthlyPool,
  listCleanJobs,
  listCleanJobMatched,
  previewCleanJob,
  upsertMonthlyCleanTask,
  listExchangeRateOptions,
  supplementCleanTask,
  downloadSupplementTemplate,
  getCleanJobProgress,
  retryCleanTask,
  checkCleanTaskCompletion,
  completeCleanTask,
} from '../../services/api'
import type {
  CleanJobItem, CleanMonthlyPoolItem, CleanJobListView, UserProfile,
  CleanMatchedGroup, CleanMatchedItem, CleanMatchedResponse, ExchangeRateOption,
  SupplementCleanTaskResult,
} from '../../services/api'
import { useCountryName } from '../../hooks/useCountryName'
import { useCategoryOptions } from '../../hooks/useCategoryOptions'
import { isModelReviewCategory, modelReviewUrl } from '../../utils/modelReview'
import { finishedCleanJobIds, formatCleanProgress, mergeCleanProgress, processingStatuses } from './cleanProgress'
import { formatCleanAccounting, formatDuplicateBasis } from './cleanAccounting'
import { FilterReason } from './FilterReason'
import { cleanStatusLabel } from './cleanReasons'
import { supplementFeedback } from './supplementFeedback'
import { jobSupplementTarget } from './supplementTarget'
import type { SupplementTarget } from './supplementTarget'

const { Text } = Typography

type CleanJobStatus = 'queued' | 'created' | 'cleaning' | 'matching' | 'processing' | 'reviewing' | 'published' | 'failed' | 'done' | 'error' | 'archived'

type CleanPreviewRow = {
  id?: number
  country_code?: string | null
  currency_code?: string | null
  platform?: string | null
  month?: string | number | null
  brand_std?: string | null
  brand?: string | null
  item_name?: string | null
  sales_qty?: number | null
  sales_amount?: number | null
  sales_amount_usd?: number | null
  price_usd?: number | null
  exchange_rate_month?: number | null
  exchange_rate_source?: string | null
  sales_amount_cny?: number | null
  price?: number | null
  price_cny?: number | null
}

type CleanPreviewResponse = {
  total: number
  rates?: Record<string, { currency_code: string; rate_to_cny: number }>
  items: CleanPreviewRow[]
}

type TaggedCleanPreviewResponse = CleanPreviewResponse & {
  jobId: number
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

type FilterState = {
  period_type?: 'month' | 'week'
  week?: number
  category_code?: string
  platform?: string
  month?: number
}

const platformOptions = [
  { value: 'jd', label: '京东' },
  { value: 'tmall', label: '天猫' },
  { value: 'taobao', label: '淘宝' },
  { value: 'kuaishou', label: '快手' },
  { value: 'douyin', label: '抖音' },
  { value: 'amazon', label: '亚马逊' },
  { value: 'shopee', label: '虾皮' },
  { value: 'tiktok', label: 'TK（TikTok）' },
]

const platformLabelMap = platformOptions.reduce<Record<string, string>>((acc, option) => {
  acc[option.value] = option.label
  return acc
}, {})

const appendableStatuses = new Set(['reviewing', 'done', 'published'])

const statusMap: Record<CleanJobStatus, { label: string; color: string }> = {
  queued: { label: '排队中', color: 'default' },
  created: { label: '已创建', color: 'default' },
  cleaning: { label: '清洗中', color: 'processing' },
  matching: { label: '匹配中', color: 'processing' },
  processing: { label: '后台处理中', color: 'processing' },
  reviewing: { label: '待处理', color: 'orange' },
  published: { label: '已发布', color: 'green' },
  failed: { label: '失败', color: 'red' },
  done: { label: '待处理', color: 'orange' },
  error: { label: '失败', color: 'red' },
  archived: { label: '已删除', color: 'default' },
}

const formatNumber = (value?: number | null) => value ?? 0

const formatText = (value?: string | number | null) => value ?? '-'

const formatPlatform = (value?: string | null) => value ? (platformLabelMap[value] ?? value) : '-'

const cleanParams = (params: FilterState) => Object.fromEntries(
  Object.entries(params).filter(([, value]) => value != null && value !== '')
) as FilterState

const collectMonths = (monthlyPool: CleanMonthlyPoolItem[], jobs: CleanJobItem[]) => {
  const months = new Set<number>()
  monthlyPool.forEach(row => {
    if (row.month != null) months.add(Number(row.month))
  })
  jobs.forEach(row => {
    if (row.month != null) months.add(Number(row.month))
  })
  return Array.from(months)
    .filter(month => Number.isFinite(month))
    .sort((a, b) => b - a)
    .map(month => ({ value: month, label: String(month) }))
}

const renderStatus = (status: string) => {
  const statusInfo = statusMap[status as CleanJobStatus] ?? { label: status || '-', color: 'default' }
  return <Tag color={statusInfo.color}>{statusInfo.label}</Tag>
}

const jobColumns = (
  onView: (id: number) => void,
  onEnter: (id: number) => void,
  onAdjust: (id: number) => void,
  onBrandClean: (id: number) => void,
  onDelete: (id: number) => void,
  view: CleanJobListView,
  onMatched: (id: number) => void,
  onRetry: (id: number) => void,
  onSupplement: (target: SupplementTarget) => void,
  supplementing: boolean,
  onComplete: (target: SupplementTarget) => void,
  checkingCompletion: boolean,
  onModelReview: (id: number) => void = () => {},
): ColumnsType<CleanJobItem> => [
  {
    title: '任务名称', dataIndex: 'task_name', width: 180,
    render: (_: string | null | undefined, row) => row.task_name || row.scope_desc || `任务 #${row.id}`,
  },
  {
    title: '品类', dataIndex: 'category_code', width: 120,
    render: formatText,
  },
  {
    title: '平台', dataIndex: 'platform', width: 100,
    render: formatPlatform,
  },
  {
    title: '原始行', dataIndex: 'row_in', width: 90,
    render: formatNumber,
  },
  {
    title: '清洗后', dataIndex: 'row_out', width: 90,
    render: formatNumber,
  },
  {
    title: '重复', dataIndex: 'row_duplicated', width: 110,
    render: (value: number | null | undefined) => value == null ? '未完整记录' : formatNumber(value),
  },
  {
    title: '待处理', dataIndex: 'pending_count', width: 90,
    render: formatNumber,
  },
  {
    title: '争议', dataIndex: 'disputed_count', width: 80,
    render: formatNumber,
  },
  {
    title: '可发布', dataIndex: 'publishable_count', width: 90,
    render: formatNumber,
  },
  {
    title: '状态 / 进度', dataIndex: 'status', width: 250,
    render: (status: string, row) => {
      if (processingStatuses.has(status)) {
        return <Space direction="vertical" size={0}>{renderStatus(status)}<Text>{formatCleanProgress(row)}</Text></Space>
      }
      if (status === 'failed' || status === 'error') {
        return <Space direction="vertical" size={0}>{renderStatus(status)}<Text type="danger" style={{ maxWidth: 230 }} ellipsis={{ tooltip: row.error_msg }}>{row.error_msg || '处理失败'}</Text></Space>
      }
      const cleanFinished = (status === 'done' || status === 'reviewing') && (row.pending_count ?? 0) === 0
      if (cleanFinished) {
        return <Tag icon={<CheckCircleFilled />} color="success">清洗完成</Tag>
      }
      return renderStatus(status)
    },
  },
  {
    title: '创建时间', dataIndex: 'created_at', width: 170,
    render: formatText,
  },
  {
    title: '最近处理', dataIndex: 'updated_at', width: 170,
    render: (v?: string | null) => v || '-',
  },
  {
    title: '操作', width: 750, fixed: 'right',
    render: (_: unknown, row) => (
      <Space size={4}>
        {view === 'active' && (
          <Button
            type="link"
            icon={<UploadOutlined />}
            size="small"
            disabled={supplementing || !jobSupplementTarget(row)}
            title={jobSupplementTarget(row) ? '上传新增数据到此任务，保留已有处理结果' : '请先完成或重试任务；任务需具备品类、平台和单个月份'}
            onClick={() => {
              const target = jobSupplementTarget(row)
              if (target) onSupplement(target)
            }}
          >补充数据</Button>
        )}
        {view === 'active' && (
          <Button
            type="link"
            size="small"
            disabled={checkingCompletion || supplementing || !jobSupplementTarget(row)}
            title="检查新分发数据和缺失的匹配结果，保留已有人工处理和发布结果"
            onClick={() => {
              const target = jobSupplementTarget(row)
              if (target) onComplete(target)
            }}
          >检查并补齐</Button>
        )}
        {view === 'active' && (
          <Button type="link" icon={<AimOutlined />} size="small" disabled={processingStatuses.has(row.status) || row.status === 'failed'} onClick={() => onEnter(row.id)}>进入处理</Button>
        )}
        {view === 'active' && row.month != null && (
          <Button type="link" icon={<LineChartOutlined />} size="small" disabled={processingStatuses.has(row.status) || row.status === 'failed'} onClick={() => onAdjust(row.id)}>数据调整</Button>
        )}
        {view === 'active' && (
          <Button type="link" icon={<TagsOutlined />} size="small" disabled={processingStatuses.has(row.status) || row.status === 'failed'} onClick={() => onBrandClean(row.id)}>只清洗品牌</Button>
        )}
        {view === 'active' && isModelReviewCategory(row.category_code || row.dispatch_category_code) && (
          <Button type="link" size="small" disabled={processingStatuses.has(row.status) || row.status === 'failed'} onClick={() => onModelReview(row.id)}>只补型号</Button>
        )}
        <Button type="link" icon={<EyeOutlined />} size="small" onClick={() => onView(row.id)}>预览</Button>
        <Button type="link" icon={<FileSearchOutlined />} size="small" onClick={() => onMatched(row.id)}>查看清洗明细</Button>
        {view === 'active' && row.can_retry && (
          <Button type="link" size="small" onClick={() => onRetry(row.id)}>重试</Button>
        )}
        {view === 'active' && (
          <Popconfirm
            title="确认删除该清洗任务？"
            okText="删除"
            cancelText="取消"
            onConfirm={() => onDelete(row.id)}
            disabled={processingStatuses.has(row.status)}
          >
            <Button type="link" danger icon={<DeleteOutlined />} size="small" disabled={processingStatuses.has(row.status)}>删除</Button>
          </Popconfirm>
        )}
      </Space>
    ),
  },
]

const getMonthlyQueueRowKey = (row: CleanMonthlyPoolItem) => `${row.category_code}-${row.platform ?? 'none'}-${row.month}-${row.week_of_month ?? 0}`

const getQueueAction = (row: CleanMonthlyPoolItem) => {
  if (!row.platform) return { label: '缺少平台', disabled: true, action: 'blocked' as const }
  if (row.existing_job_status && processingStatuses.has(row.existing_job_status)) {
    return { label: '处理中', disabled: true, action: 'processing' as const }
  }
  if (row.existing_job_status === 'archived' && row.has_reviewed_or_published) {
    return { label: '强制重建', disabled: false, action: 'rebuild' as const }
  }
  if ((row.pending_count ?? 0) === 0 && (row.queued_count ?? 0) > 0) {
    return { label: '重新清洗', disabled: false, action: 'recleaned' as const }
  }
  if (!row.existing_job_id) return { label: '创建任务', disabled: false, action: 'created' as const }
  if (row.existing_job_status && appendableStatuses.has(row.existing_job_status)) {
    return { label: '追加到任务', disabled: false, action: 'appended' as const }
  }
  return { label: '先处理失败任务', disabled: true, action: 'blocked' as const }
}

const monthlyQueueColumns = (
  onUpsert: (row: CleanMonthlyPoolItem) => void,
  upsertingRowKey: string | null,
  operationDisabled: boolean,
): ColumnsType<CleanMonthlyPoolItem> => [
  {
    title: '品类', dataIndex: 'category_name', width: 140,
    render: (_: string | null | undefined, row) => row.category_name || row.category_code,
  },
  {
    title: '平台', dataIndex: 'platform', width: 100,
    render: formatPlatform,
  },
  {
    title: '周期', dataIndex: 'month', width: 170,
    render: (value: number, row) => `${value}${row.week_of_month ? ` ${formatWeek(row.week_of_month)}` : ' 月度'}`,
  },
  {
    title: '分发数量', dataIndex: 'dispatched_count', width: 110,
    render: formatNumber,
  },
  {
    title: '待入队数量', dataIndex: 'pending_count', width: 130,
    render: formatNumber,
  },
  {
    title: '操作', width: 120, fixed: 'right',
    render: (_: unknown, row) => {
      const action = getQueueAction(row)
      const rowKey = getMonthlyQueueRowKey(row)
      const isCurrentRowUpserting = upsertingRowKey === rowKey
      return (
        <Button
          type="primary"
          size="small"
          title={action.action === 'recleaned'
            ? '按最新分发结果重新清洗，会移出旧批次命中数据'
            : action.action === 'appended' ? '只处理待入队的新增数据，保留原有人工处理和发布结果' : undefined}
          disabled={action.disabled || operationDisabled || (!!upsertingRowKey && !isCurrentRowUpserting)}
          loading={isCurrentRowUpserting}
          onClick={() => onUpsert(row)}
        >
          {action.label}
        </Button>
      )
    },
  },
]

const buildPreviewCols = (
  displayCurrency: string,
  countryName: (code?: string | null) => string,
  rates?: Record<string, { currency_code: string; rate_to_cny: number }>,
): ColumnsType<CleanPreviewRow> => {
  return [
    {
      title: '国家', dataIndex: 'country_code', width: 120,
      render: countryName,
    },
    {
      title: '平台', dataIndex: 'platform', width: 90,
      render: formatText,
    },
    {
      title: '月份', dataIndex: 'month', width: 90,
      render: formatText,
    },
    {
      title: '品牌', dataIndex: 'brand_std', width: 110,
      render: (_: string | null | undefined, row) => row.brand_std || row.brand || '-',
    },
    {
      title: '宝贝名称', dataIndex: 'item_name', ellipsis: true,
      render: formatText,
    },
    {
      title: '销量', dataIndex: 'sales_qty', width: 80,
      render: formatNumber,
    },
    {
      title: '销售额', dataIndex: 'sales_amount', width: 130,
      render: (_: unknown, row) => formatCurrencyAmount(row, 'sales_amount', displayCurrency, rates),
    },
    {
      title: '价格', dataIndex: 'price', width: 130,
      render: (_: unknown, row) => formatCurrencyAmount(row, 'price', displayCurrency, rates),
    },
    { title: '采用汇率', width: 200, render: (_: unknown, row) => rateDescription(row) },
  ]
}

const MATCH_SOURCE_LABEL: Record<string, string> = {
  task_edit: '当月修改',
  previous_edit: '上月修改命中',
  s0: 'URL映射命中',
  's0.2': '历史库(旧)',
  historical: '历史库命中',
  's0.5': '规则命中',
  s1: '品牌字段匹配',
  s2: '标题品牌码匹配',
  s3: '标题品牌名匹配',
  s4: '型号码兜底',
  manual: '人工确认',
}

const matchedSourceLabel = (source?: string | null) => (source ? MATCH_SOURCE_LABEL[source] ?? source : '-')

const cleanReasonCol: ColumnsType<CleanMatchedItem>[number] = {
  title: '清洗原因', width: 360,
  render: (_: unknown, row) => <FilterReason
    reason={row.clean_reason || row.matched_reason}
    title="完整清洗原因"
    emptyText="未记录清洗原因"
  />,
}

const buildMatchedMappingCols = (countryName: (code?: string | null) => string): ColumnsType<CleanMatchedItem> => [
  { title: '处理状态', dataIndex: 'match_status', width: 110, render: cleanStatusLabel },
  {
    title: '国家', dataIndex: 'country_code', width: 120,
    render: countryName,
  },
  {
    title: '平台', dataIndex: 'platform', width: 80,
    render: formatText,
  },
  {
    title: '商品名称', dataIndex: 'item_name', ellipsis: true,
    render: formatText,
  },
  {
    title: '原始品牌', dataIndex: 'brand_raw', width: 110,
    render: formatText,
  },
  {
    title: '匹配型号', width: 150,
    render: (_: unknown, row) => {
      const series = (row.series || '').trim()
      if (!row.brand_code && !row.model_code && !series) return '-'
      return [row.brand_code || '-', series || null, row.model_code || '-'].filter(Boolean).join(' ')
    },
  },
  {
    title: '匹配来源', dataIndex: 'match_source', width: 130,
    render: matchedSourceLabel,
  },
  cleanReasonCol,
  {
    title: '销量', dataIndex: 'sales_qty', width: 80,
    render: formatNumber,
  },
  {
    title: '销售额', dataIndex: 'sales_amount', width: 110,
    render: (v: number | null | undefined) => v != null ? Number(v).toLocaleString() : '-',
  },
]

const matchedFilteredCols: ColumnsType<CleanMatchedItem> = [
  {
    title: '平台', dataIndex: 'platform', width: 80,
    render: formatText,
  },
  {
    title: '商品名称', dataIndex: 'item_name', ellipsis: true,
    render: formatText,
  },
  {
    title: '原始品牌', dataIndex: 'brand_raw', width: 110,
    render: formatText,
  },
  {
    title: '命中来源', width: 150,
    render: (_: unknown, row) => row.intervention_rule_name || row.matched_keyword || '-',
  },
  cleanReasonCol,
  {
    title: '销量', dataIndex: 'sales_qty', width: 80,
    render: formatNumber,
  },
  {
    title: '销售额', dataIndex: 'sales_amount', width: 110,
    render: (v: number | null | undefined) => v != null ? Number(v).toLocaleString() : '-',
  },
]

const matchedTabLabels: Record<CleanMatchedGroup, string> = {
  mapping: '映射匹配',
  interference_link: '干扰链接',
  interference_archive: '规则过滤',
  duplicates: '重复明细',
  other: '其他处理明细',
}

const matchedDuplicateCols: ColumnsType<CleanMatchedItem> = [
  { title: '平台', dataIndex: 'platform', width: 80, render: formatPlatform },
  { title: '重复商品', width: 270,
    render: (_, row) => <Space direction="vertical" size={0} style={{ maxWidth: 240 }}><Text style={{ maxWidth: 240 }} ellipsis={{ tooltip: row.item_name }}>{row.item_name || '-'}</Text><Text type="secondary">原始记录 #{row.raw_data_id} · 文件 #{row.file_id}</Text></Space> },
  { title: '保留商品', width: 270,
    render: (_, row) => row.kept_raw_data_id != null
      ? <Space direction="vertical" size={0} style={{ maxWidth: 240 }}><Text style={{ maxWidth: 240 }} ellipsis={{ tooltip: row.kept_item_name }}>{row.kept_item_name || '-'}</Text><Text type="secondary">原始记录 #{row.kept_raw_data_id} · 文件 #{row.kept_file_id}</Text></Space>
      : '保留记录的来源未记录' },
  { title: '去重依据', width: 340, render: (_, row) => formatDuplicateBasis(row) },
  cleanReasonCol,
  { title: '记录时间', dataIndex: 'created_at', width: 170, render: formatText },
]

export default function CleanPage() {
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const currentUser = readStoredUser()
  const { options: categoryOptions, loading: categoryLoading } = useCategoryOptions()
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter(c => allowed.has(c.value))
  }, [categoryOptions, currentUser])
  const [filters, setFilters] = useState<FilterState>(() => {
    const monthRaw = searchParams.get('month')
    return {
      period_type: searchParams.get('period_type') === 'week' ? 'week' : 'month',
      week: parseWeekScope(searchParams.get('week')),
      category_code: searchParams.get('category_code') || undefined,
      platform: searchParams.get('platform') || undefined,
      month: monthRaw && /^\d{6}$/.test(monthRaw) ? Number(monthRaw) : undefined,
    }
  })
  const hasCategory = !!filters.category_code
  const [jobView, setJobView] = useState<CleanJobListView>('active')
  const [jobSortBy, setJobSortBy] = useState<'created_at' | 'updated_at'>('created_at')
  const [previewJobId, setPreviewJobId] = useState<number | null>(null)
  const [previewPage, setPreviewPage] = useState(1)
  const [previewCurrency, setPreviewCurrency] = useState('original')
  const [matchedJobId, setMatchedJobId] = useState<number | null>(null)
  const [matchedGroup, setMatchedGroup] = useState<CleanMatchedGroup>('mapping')
  const [matchedPage, setMatchedPage] = useState(1)
  const [matchedKeyword, setMatchedKeyword] = useState('')
  const [matchedKeywordInput, setMatchedKeywordInput] = useState('')
  const [matchedPriceMin, setMatchedPriceMin] = useState<number | null>(null)
  const [matchedPriceMax, setMatchedPriceMax] = useState<number | null>(null)
  const [upsertingRowKey, setUpsertingRowKey] = useState<string | null>(null)
  const [selectedMonthlyRowKeys, setSelectedMonthlyRowKeys] = useState<Key[]>([])
  const [batchUpserting, setBatchUpserting] = useState(false)
  const [supplementJob, setSupplementJob] = useState<SupplementTarget | null>(null)
  const [supplementFile, setSupplementFile] = useState<File | null>(null)
  const [supplementFileList, setSupplementFileList] = useState<UploadFile[]>([])
  const [supplementing, setSupplementing] = useState(false)
  const [downloadingSupplementTemplate, setDownloadingSupplementTemplate] = useState(false)
  const [supplementResult, setSupplementResult] = useState<SupplementCleanTaskResult | null>(null)
  const [checkingCompletion, setCheckingCompletion] = useState(false)

  const requestParams = useMemo(() => cleanParams(filters), [filters])
  const monthlyPoolRequestParams = useMemo(() => ({ ...requestParams, limit: 50 }), [requestParams])
  const jobRequestParams = useMemo(
    () => ({ ...requestParams, view: jobView, sort_by: jobSortBy, order: 'desc' as const }),
    [requestParams, jobView, jobSortBy]
  )

  const {
    data: monthlyPoolData,
    loading: monthlyPoolLoading,
    refresh: refreshMonthlyPool,
  } = useRequest(
    () => hasCategory
      ? getCleanMonthlyPool(monthlyPoolRequestParams).then(r => r.data)
      : Promise.resolve([] as CleanMonthlyPoolItem[]),
    { refreshDeps: [monthlyPoolRequestParams, hasCategory] },
  )

  const { data: jobsData, loading: jobsLoading, refresh: refreshJobs } = useRequest(
    () => hasCategory
      ? listCleanJobs(jobRequestParams).then(r => r.data as CleanJobItem[])
      : Promise.resolve([] as CleanJobItem[]),
    { refreshDeps: [jobRequestParams, hasCategory] },
  )

  const notifiedFinishedJobs = useRef(new Set<number>())
  useEffect(() => {
    (jobsData ?? []).filter(job => processingStatuses.has(job.status)).forEach(job => notifiedFinishedJobs.current.delete(job.id))
  }, [jobsData])
  const progressIds = useMemo(() => (jobsData ?? []).map(job => job.id), [jobsData])
  const { data: progressData } = useRequest(
    () => getCleanJobProgress(progressIds),
    {
      ready: hasCategory && progressIds.length > 0,
      refreshDeps: [progressIds, hasCategory],
      pollingInterval: (jobsData ?? []).some(job => processingStatuses.has(job.status)) ? 3000 : 0,
      pollingWhenHidden: false,
      onSuccess: progress => {
        progress.filter(row => processingStatuses.has(row.status)).forEach(row => notifiedFinishedJobs.current.delete(row.id))
        const finished = finishedCleanJobIds(jobsData ?? [], progress).filter(id => !notifiedFinishedJobs.current.has(id))
        if (finished.length > 0) {
          finished.forEach(id => notifiedFinishedJobs.current.add(id))
          refreshJobs()
          refreshMonthlyPool()
        }
      },
    },
  )
  const jobs = useMemo(() => mergeCleanProgress(jobsData ?? [], progressData ?? []), [jobsData, progressData])
  const monthlyPool = monthlyPoolData ?? []
  const selectedMonthlyRowKeySet = useMemo(() => new Set(selectedMonthlyRowKeys), [selectedMonthlyRowKeys])
  const selectedActionableRows = useMemo(
    () => monthlyPool.filter(row => selectedMonthlyRowKeySet.has(getMonthlyQueueRowKey(row)) && !getQueueAction(row).disabled && getQueueAction(row).action !== 'rebuild' && row.platform),
    [monthlyPool, selectedMonthlyRowKeySet]
  )
  const monthOptions = useMemo(() => collectMonths(monthlyPool, jobsData ?? []), [monthlyPool, jobsData])
  const summary = useMemo(() => {
    const activeProcessingStatuses = processingStatuses

    return {
      pendingTasks: jobs.filter(job => (job.pending_count ?? 0) + (job.disputed_count ?? 0) > 0).length,
      processingTasks: jobs.filter(job => activeProcessingStatuses.has(job.status)).length,
      publishableRecords: jobs.reduce((sum, job) => sum + (job.publishable_count ?? 0), 0),
      totalTasks: jobs.length,
    }
  }, [jobs])

  const { run: handleUpsertMonthlyTask } = useRequest(
    async (row: CleanMonthlyPoolItem) => {
      const rowKey = getMonthlyQueueRowKey(row)
      setUpsertingRowKey(rowKey)
      try {
        const action = getQueueAction(row).action
        if (action === 'rebuild') {
          const confirmed = await new Promise<boolean>(resolve => {
            Modal.confirm({
              title: '强制重建清洗任务？',
              content: '该任务已有人工处理或发布记录。重建将删除已发布的分析数据（分析库）、人工处理结果和清洗产物，并从原始数据重新清洗匹配。此操作不可撤销。',
              okText: '强制重建',
              okType: 'danger',
              cancelText: '取消',
              onOk: () => resolve(true),
              onCancel: () => resolve(false),
            })
          })
          if (!confirmed) return
        }
        const response = await upsertMonthlyCleanTask({
          category_code: row.category_code,
          platform: row.platform!,
          month: row.month,
          week: row.week_of_month || undefined,
          rules: action === 'appended' ? undefined : { dedup: true },
          force_reclean: action === 'recleaned',
          force_rebuild: action === 'rebuild',
        })
        const successText =
          action === 'recleaned'
            ? '已按最新分发结果重新清洗'
            : action === 'rebuild'
              ? '已强制重建清洗任务'
              : action === 'appended' || response.data.action === 'appended'
                ? '已追加到清洗任务'
                : '已创建清洗任务'
        if (response.data.match_status === 'unchanged') {
          message.info('没有新增数据，无需追加清洗')
        } else {
          message.success(response.data.match_status === 'queued'
            ? response.data.action === 'appended' && action !== 'recleaned' && action !== 'rebuild'
              ? `本次新增 ${response.data.snapshot_count} 条，已加入清洗队列`
              : '已加入清洗队列，可在下方查看进度'
            : successText)
        }
        refreshMonthlyPool()
        refreshJobs()
      } finally {
        setUpsertingRowKey(null)
      }
    },
    { manual: true }
  )

  const handleComplete = async (target: SupplementTarget) => {
    setCheckingCompletion(true)
    try {
      const { data: plan } = await checkCleanTaskCompletion(target.id)
      if (plan.new_items + plan.missing_results === 0) {
        message.info('检查完成，没有新增分发数据或缺失结果，无需补齐')
        return
      }
      Modal.confirm({
        title: '检查并补齐数据',
        content: `发现 ${plan.new_items} 条新分发数据、${plan.missing_results} 条缺少匹配结果的数据。只处理这些条目，保留已有人工处理和发布结果。`,
        okText: '补齐数据',
        cancelText: '取消',
        onOk: async () => {
          const { data: result } = await completeCleanTask(target.id)
          message[result.match_status === 'unchanged' ? 'info' : 'success'](
            result.match_status === 'unchanged' ? '数据已齐全，无需补齐'
              : `新增 ${result.new_items} 条、补齐缺失结果 ${result.missing_results} 条，已加入处理队列`,
          )
          refreshMonthlyPool()
          refreshJobs()
        },
      })
    } finally {
      setCheckingCompletion(false)
    }
  }

  const { run: handleDeleteJob } = useRequest(
    async (jobId: number) => {
      await deleteCleanJob(jobId)
      message.success('清洗任务已删除')
      refreshMonthlyPool()
      refreshJobs()
    },
    { manual: true }
  )

  const closeSupplement = () => {
    if (supplementing) return
    setSupplementJob(null)
    setSupplementFile(null)
    setSupplementFileList([])
    setSupplementResult(null)
  }

  const openSupplement = (target: SupplementTarget) => {
    setSupplementFile(null)
    setSupplementFileList([])
    setSupplementResult(null)
    setSupplementJob(target)
  }

  const handleDownloadSupplementTemplate = async () => {
    setDownloadingSupplementTemplate(true)
    try {
      const response = await downloadSupplementTemplate()
      const url = URL.createObjectURL(response.data)
      const link = document.createElement('a')
      link.href = url
      link.download = '补充数据上传示例.xlsx'
      document.body.appendChild(link)
      link.click()
      link.remove()
      URL.revokeObjectURL(url)
    } catch {
      // 错误信息由请求拦截器统一提示，可再次点击下载
    } finally {
      setDownloadingSupplementTemplate(false)
    }
  }

  const handleSupplement = async () => {
    if (!supplementJob) return
    if (!supplementFile) {
      message.warning('请先选择补充数据文件')
      return
    }
    const formData = new FormData()
    formData.append('file', supplementFile)
    setSupplementing(true)
    try {
      const result = await supplementCleanTask(supplementJob.id, formData)
      setSupplementResult(result)
      const feedback = supplementFeedback(result)
      message[feedback.type === 'info' ? 'info' : 'success'](feedback.message)
      refreshMonthlyPool()
      refreshJobs()
    } catch {
      // 错误信息由请求拦截器统一提示
    } finally {
      setSupplementing(false)
    }
  }

  const handleBatchUpsertMonthlyTasks = async () => {
    if (batchUpserting) return

    const rows = selectedActionableRows
    if (rows.length === 0) {
      message.warning('请选择可创建或可追加的队列项')
      return
    }

    setBatchUpserting(true)
    let successCount = 0
    let failedCount = 0
    let unchangedCount = 0

    try {
      for (const row of rows) {
        try {
          const response = await upsertMonthlyCleanTask({
            category_code: row.category_code,
            platform: row.platform!,
            month: row.month,
          week: row.week_of_month || undefined,
            rules: getQueueAction(row).action === 'appended' ? undefined : { dedup: true },
          })
          if (response.data.match_status === 'unchanged') unchangedCount += 1
          else successCount += 1
        } catch {
          failedCount += 1
        }
      }

      if (failedCount === 0) {
        if (successCount > 0) message.success(`已提交 ${successCount} 个清洗任务，可在下方查看进度${unchangedCount ? `；${unchangedCount} 个无新增数据` : ''}`)
        else message.info('没有新增数据，无需追加清洗')
      } else if (successCount > 0) {
        message.warning(`已创建/追加 ${successCount} 个清洗任务，${failedCount} 个失败`)
      } else {
        message.error('批量创建/追加失败')
      }

      setSelectedMonthlyRowKeys([])
      refreshMonthlyPool()
      refreshJobs()
    } finally {
      setBatchUpserting(false)
    }
  }

  const monthlyRowSelection = {
    selectedRowKeys: selectedMonthlyRowKeys,
    onChange: (keys: Key[]) => {
      setSelectedMonthlyRowKeys(keys)
    },
    getCheckboxProps: (row: CleanMonthlyPoolItem) => ({
      disabled: getQueueAction(row).disabled || getQueueAction(row).action === 'rebuild' || !!upsertingRowKey || batchUpserting,
    }),
  }

  const { data: previewData, loading: previewLoading } = useRequest(
    async () => {
      const jobId = previewJobId!
      const response = await previewCleanJob(jobId, { page: previewPage, page_size: 20 })
      return { ...(response.data as CleanPreviewResponse), jobId }
    },
    { ready: previewJobId != null, refreshDeps: [previewJobId, previewPage] }
  )
  const currentPreviewData: TaggedCleanPreviewResponse | undefined = previewData?.jobId === previewJobId ? previewData : undefined
  const { data: rateOptionsData } = useRequest(
    () => listExchangeRateOptions().then(r => r.data),
    { refreshDeps: [] }
  )
  const rateOptions: ExchangeRateOption[] = rateOptionsData ?? []
  const countryName = useCountryName()
  const matchedMappingCols = useMemo(() => buildMatchedMappingCols(countryName), [countryName])
  const previewCols = useMemo(
    () => buildPreviewCols(previewCurrency, countryName, currentPreviewData?.rates),
    [previewCurrency, countryName, currentPreviewData?.rates],
  )

  const { data: matchedData, loading: matchedLoading } = useRequest(
    async () => {
      const jobId = matchedJobId!
      const response = await listCleanJobMatched(jobId, {
        group: matchedGroup,
        page: matchedPage,
        page_size: 20,
        keyword: matchedKeyword || undefined,
        price_min: matchedPriceMin ?? undefined,
        price_max: matchedPriceMax ?? undefined,
      })
      return { ...response.data, jobId }
    },
    { ready: matchedJobId != null, refreshDeps: [matchedJobId, matchedGroup, matchedPage, matchedKeyword, matchedPriceMin, matchedPriceMax] }
  )
  const currentMatchedData: (CleanMatchedResponse & { jobId: number }) | undefined =
    matchedData?.jobId === matchedJobId && matchedData.group === matchedGroup ? matchedData : undefined

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card title="待入清洗队列">
        <Alert
          type="info"
          showIcon
          style={{ marginBottom: 16 }}
          message="有新分发数据可追加到原任务；也可在下方任务列表点击“检查并补齐”，追加新数据或补齐缺失的匹配结果，保留已有人工处理和发布结果。"
        />
        <Row gutter={16} style={{ marginBottom: 16 }}>
          <Col span={6}>
            <Select
              allowClear
              showSearch
              placeholder="全部品类"
              loading={categoryLoading}
              options={visibleCategoryOptions}
              value={filters.category_code}
              onChange={value => setFilters(prev => ({ ...prev, category_code: value }))}
              optionFilterProp="label"
              style={{ width: '100%' }}
            />
          </Col>
          <Col span={6}>
            <Select
              allowClear
              placeholder="全部平台"
              options={platformOptions}
              value={filters.platform}
              onChange={value => setFilters(prev => ({ ...prev, platform: value }))}
              style={{ width: '100%' }}
            />
          </Col>
          <Col span={6}>
            <Select
              allowClear
              placeholder="全部月份"
              options={monthOptions}
              value={filters.month}
              onChange={value => setFilters(prev => ({ ...prev, month: value }))}
              style={{ width: '100%' }}
            />
          </Col>
        </Row>
        <div style={{ marginBottom: 16 }}><DataPeriodFilter value={filters.period_type ?? 'month'} week={filters.week}
          onChange={(period_type, week) => { setFilters(prev => ({ ...prev, period_type, week })); setSelectedMonthlyRowKeys([]) }} /></div>
        <Row justify="space-between" align="middle" style={{ marginBottom: 16 }}>
          <Col>已选择 {selectedActionableRows.length} 项</Col>
          <Col>
            <Button
              type="primary"
              disabled={selectedActionableRows.length === 0 || !!upsertingRowKey || batchUpserting}
              loading={batchUpserting}
              onClick={handleBatchUpsertMonthlyTasks}
            >
              批量创建/追加任务
            </Button>
          </Col>
        </Row>
        {!hasCategory ? (
          <Alert type="info" showIcon message="请先选择品类，再查看待入清洗队列" />
        ) : (
          <>
            <Text type="secondary">已有清洗任务补充新数据，可直接使用下方任务列表中的「补充数据」，无需重新创建或强制重建任务。</Text>
            <Table
              dataSource={monthlyPool}
              columns={monthlyQueueColumns(handleUpsertMonthlyTask, upsertingRowKey, batchUpserting || supplementing)}
              rowKey={getMonthlyQueueRowKey}
              rowSelection={monthlyRowSelection}
              size="small"
              loading={monthlyPoolLoading}
              scroll={{ x: 900 }}
              pagination={{ pageSize: 10 }}
            />
          </>
        )}
      </Card>

      <Card title="清洗任务">
        {!hasCategory ? (
          <Alert type="info" showIcon message="请先选择品类，再查看清洗任务" />
        ) : (
          <>
            <Row gutter={16} style={{ marginBottom: 16 }}>
              <Col span={6}><Statistic title="待处理任务" value={summary.pendingTasks} valueStyle={{ color: '#d48806' }} /></Col>
              <Col span={6}><Statistic title="后台处理中" value={summary.processingTasks} valueStyle={{ color: '#1677ff' }} /></Col>
              <Col span={6}><Statistic title="可发布记录" value={summary.publishableRecords} valueStyle={{ color: '#3f8600' }} /></Col>
              <Col span={6}><Statistic title="任务总数" value={summary.totalTasks} /></Col>
            </Row>
            <Tabs
              activeKey={jobView}
              onChange={key => setJobView(key as CleanJobListView)}
              tabBarExtraContent={
                <Select
                  style={{ width: 180 }}
                  value={jobSortBy}
                  onChange={value => setJobSortBy(value)}
                  options={[
                    { value: 'created_at', label: '按创建时间排序' },
                    { value: 'updated_at', label: '按最近处理排序' },
                  ]}
                />
              }
              items={[
                { key: 'active', label: '清洗任务' },
                { key: 'archived', label: '已删除' },
              ]}
            />
            <Table
              dataSource={jobs}
              columns={jobColumns(
                id => { setPreviewJobId(id); setPreviewPage(1) },
                id => navigate(`/match?job_id=${id}`),
                id => { const week = (jobsData ?? []).find(job => job.id === id)?.week_of_month; navigate(`/data-adjustment?clean_job_id=${id}${week ? `&period_type=week&week=${week}` : ''}`) },
                id => navigate(`/brand-clean?clean_job_id=${id}`),
                handleDeleteJob,
                jobView,
                id => { setMatchedJobId(id); setMatchedGroup('mapping'); setMatchedPage(1); setMatchedKeyword(''); setMatchedKeywordInput('') },
                async id => {
                  await retryCleanTask(id)
                  message.success('已重新加入清洗队列')
                  refreshJobs()
                  refreshMonthlyPool()
                },
                openSupplement,
                supplementing,
                handleComplete,
                checkingCompletion,
                id => navigate(modelReviewUrl(id)),
              )}
              rowKey="id"
              size="small"
              loading={jobsLoading}
              scroll={{ x: 1360 }}
              pagination={{ pageSize: 10 }}
            />
          </>
        )}
      </Card>

      <Modal
        title={supplementJob
          ? `补充数据 · ${supplementJob.task_name || `任务 #${supplementJob.id}`}`
          : '补充数据'}
        open={!!supplementJob}
        onCancel={closeSupplement}
        onOk={handleSupplement}
        okText="上传并提交"
        cancelText="取消"
        confirmLoading={supplementing}
        okButtonProps={{ disabled: !supplementFile || !!supplementResult }}
        width={600}
        destroyOnClose
      >
        {supplementJob && (
          <Space direction="vertical" size={12} style={{ width: '100%' }}>
            <Alert
              type="info"
              showIcon
              message="只处理本任务尚未收录的商品"
              description={`任务范围：${supplementJob.category_code || '-'} / ${formatPlatform(supplementJob.platform)} / ${supplementJob.month ?? '-'}${supplementJob.week_of_month ? ` ${formatWeek(supplementJob.week_of_month)}` : ' 月度'}。按国家、平台、月份、周次和商品ID核对。原始库已有时沿用库中标题、销量和价格；未分发至本品类时需要数据管理权限。任务已有和文件内重复的行会跳过，仅新增到任务的行进入后台清洗和匹配。`}
            />
            <Space align="start">
              <Button
                icon={<DownloadOutlined />}
                loading={downloadingSupplementTemplate}
                onClick={handleDownloadSupplementTemplate}
              >
                下载示例
              </Button>
              <Text type="secondary">含两行示例和字段说明；替换示例数据、保留表头后即可上传。品类、平台、月份和周次沿用当前任务。</Text>
            </Space>
            <Upload.Dragger
              accept=".xlsx,.xls,.csv"
              maxCount={1}
              fileList={supplementFileList}
              disabled={supplementing || !!supplementResult}
              beforeUpload={file => {
                setSupplementFile(file as File)
                setSupplementFileList([file as UploadFile])
                return false
              }}
              onRemove={() => {
                setSupplementFile(null)
                setSupplementFileList([])
                return true
              }}
            >
              <p className="ant-upload-drag-icon"><InboxOutlined /></p>
              <p className="ant-upload-text">点击或拖拽文件到这里</p>
              <p className="ant-upload-hint">支持 .xlsx / .xls / .csv；可下载示例填写，或沿用系统已有的上传列模板</p>
            </Upload.Dragger>
            {supplementResult && (
              <>
                <Alert {...supplementFeedback(supplementResult)} showIcon />
                <Row gutter={16}>
                  <Col span={6}><Statistic title="文件总行数" value={supplementResult.total_rows} /></Col>
                  <Col span={6}><Statistic title="新增入库" value={supplementResult.inserted_rows} valueStyle={{ color: '#3f8600' }} /></Col>
                  <Col span={6}><Statistic title="复用原始记录" value={supplementResult.reused_rows ?? 0} /></Col>
                  <Col span={6}><Statistic title="重复跳过" value={supplementResult.duplicate_rows} /></Col>
                </Row>
                <Row gutter={16}>
                  <Col span={8}><Statistic title="追加到任务" value={supplementResult.appended_items} /></Col>
                  <Col span={8}><Statistic title={supplementResult.match_status === 'queued' ? '提交时已匹配' : '任务已匹配'} value={supplementResult.matched_count} /></Col>
                  <Col span={8}><Statistic title={supplementResult.match_status === 'queued' ? '提交时待处理' : '任务待处理'} value={supplementResult.pending_count} valueStyle={{ color: '#d48806' }} /></Col>
                </Row>
                <Text type="secondary">
                  提交时任务行数：原始行 {supplementResult.row_in}，清洗后 {supplementResult.row_out}，过滤 {supplementResult.row_filtered}
                </Text>
              </>
            )}
          </Space>
        )}
      </Modal>

      <Modal
        title={
          <Space>
            <span>{`清洗结果预览（任务 #${previewJobId}）`}</span>
            <Text type="secondary" style={{ fontSize: 12 }}>显示币种</Text>
            <Select
              aria-label="显示币种"
              size="small"
              style={{ width: 170 }}
              value={previewCurrency}
              onChange={setPreviewCurrency}
              options={[
                { value: 'original', label: '原币' },
                { value: 'CNY', label: '人民币（CNY）' },
                { value: 'USD', label: '美元（USD）' },
                ...rateOptions.filter((option, index, all) => option.country_code !== 'CN' && option.country_code !== 'US' && all.findIndex(o => o.country_code === option.country_code) === index).map(option => ({
                  value: option.country_code,
                  label: `${option.country_name}（${option.currency_code}）`,
                })),
              ]}
            />
          </Space>
        }
        open={previewJobId != null}
        onCancel={() => setPreviewJobId(null)}
        footer={null}
        width={1100}
      >
        <Table
          dataSource={currentPreviewData?.items ?? []}
          columns={previewCols}
          rowKey={(row, index) => String(row.id ?? index)}
          size="small"
          loading={previewLoading}
          scroll={{ x: 900 }}
          pagination={{
            current: previewPage,
            pageSize: 20,
            total: currentPreviewData?.total ?? 0,
            onChange: setPreviewPage,
            showSizeChanger: false,
            showTotal: t => `共 ${t} 条`,
          }}
        />
      </Modal>

      <Modal
        title={`清洗明细（任务 #${matchedJobId}）`}
        open={matchedJobId != null}
        onCancel={() => setMatchedJobId(null)}
        footer={null}
        width={1200}
      >
        {currentMatchedData?.accounting && <Alert {...formatCleanAccounting(currentMatchedData.accounting)} showIcon style={{ marginBottom: 16 }} />}
        <Tabs
          activeKey={matchedGroup}
          onChange={key => { setMatchedGroup(key as CleanMatchedGroup); setMatchedPage(1) }}
          items={(Object.keys(matchedTabLabels) as CleanMatchedGroup[]).map(key => ({
            key,
            label: `${matchedTabLabels[key]}（${currentMatchedData?.counts?.[key] ?? 0}）`,
          }))}
        />
        <Typography.Paragraph type="secondary">
          每条记录展示已保存的匹配、过滤、去重或人工处理依据，可点击「查看完整原因」展开并复制；未保存的历史依据会明确标注。
        </Typography.Paragraph>
        <Space style={{ marginBottom: 12 }} wrap>
          <Input.Search
            allowClear
            placeholder={matchedGroup === 'duplicates' ? '搜索重复或保留商品名称' : '按商品名称搜索'}
            style={{ width: 260 }}
            value={matchedKeywordInput}
            onChange={e => setMatchedKeywordInput(e.target.value)}
            onSearch={v => { setMatchedKeyword(v.trim()); setMatchedPage(1) }}
          />
          <InputNumber
            placeholder="价格下限"
            min={0}
            style={{ width: 130 }}
            value={matchedPriceMin ?? undefined}
            onChange={value => { setMatchedPriceMin(value ?? null); setMatchedPage(1) }}
            addonAfter="元"
          />
          <InputNumber
            placeholder="价格上限"
            min={0}
            style={{ width: 130 }}
            value={matchedPriceMax ?? undefined}
            onChange={value => { setMatchedPriceMax(value ?? null); setMatchedPage(1) }}
            addonAfter="元"
          />
        </Space>
        <Table
          dataSource={currentMatchedData?.items ?? []}
          columns={matchedGroup === 'mapping' || matchedGroup === 'other' ? matchedMappingCols : matchedGroup === 'duplicates' ? matchedDuplicateCols : matchedFilteredCols}
          rowKey="id"
          size="small"
          loading={matchedLoading}
          scroll={{ x: 1500 }}
          pagination={{
            current: matchedPage,
            pageSize: 20,
            total: currentMatchedData?.total ?? 0,
            onChange: setMatchedPage,
            showSizeChanger: false,
            showTotal: t => `共 ${t} 条`,
          }}
        />
      </Modal>
    </Space>
  )
}
