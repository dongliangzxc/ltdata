import { formatWeek } from '../../utils/dataPeriod'
import DataPeriodFilter from '../../components/DataPeriodFilter'
import { useEffect, useMemo, useState } from 'react'
import { Alert, Button, Card, Checkbox, Col, Collapse, Progress, Row, Select, Space, Statistic, Table, Tag, Typography } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { ReloadOutlined } from '@ant-design/icons'
import { useRequest } from 'ahooks'
import {
  getPlatformStatsOverview,
  getPlatformStatsProgress,
  type PlatformStatsOverview,
  type PlatformStatsProgress,
} from '../../services/api'

const { Text } = Typography

type CategoryRow = PlatformStatsOverview['categories'][number]
type MonthlyRow = PlatformStatsOverview['monthly'][number]
type SourceRow = PlatformStatsOverview['sources'][number]
type ProgressRow = PlatformStatsProgress['categories'][number]
type ProgressSummary = Omit<PlatformStatsProgress, 'months' | 'categories'>

const DEFAULT_PROGRESS_CATEGORY_CODES = [
  'camera', // 监控摄像头
  'smartwatch', // 智能手表手环
  'power_bank', // 移动电源
  'tablet', // 智能平板
  'router', // 路由器
  'kids_smartwatch', // 儿童手表
  'smart_speaker', // 智能音箱
  'dict_pen', // 词典笔
  'soundbar', // 回音壁
  'smart_lock', // 智能门锁
  'dashcam', // 行车记录仪
  'projector', // 智能投影
  'edu_tablet', // 学习平板
  'vrar', // XR和智能眼镜
  'video_doorbell', // 可视门铃
  'smart_scale', // 智能秤
  'eye_protection_lamp', // 护眼灯
]

const platformLabelMap: Record<string, string> = {
  jd: '京东',
  tmall: '天猫',
  taobao: '淘宝',
  douyin: '抖音', kuaishou: '快手',
  amazon: '亚马逊',
  shopee: '虾皮', tiktok: 'TK（TikTok）',
}

const sourceLabelMap: Record<string, string> = {
  s0: 'URL 映射',
  's0.2': '历史库',
  historical: '历史库',
  's0.5': '显式规则',
  s1: '文本-原始品牌',
  s2: '文本-品牌码',
  s3: '文本-品牌名',
  s4: '文本-长码兜底',
  manual: '人工',
  exclude_reuse: '沿用排除',
  '': '未命中',
}

const statusLabelMap: Record<string, { label: string; color: string }> = {
  url_matched: { label: '精准匹配', color: 'green' },
  matched: { label: '自动匹配', color: 'cyan' },
  confirmed: { label: '人工/模型确认', color: 'blue' },
  excluded: { label: '已排除', color: 'default' },
  ignored: { label: '已忽略', color: 'default' },
  pending: { label: '待匹配', color: 'orange' },
  text_only: { label: 'URL 待确认', color: 'gold' },
  disputed: { label: '争议', color: 'red' },
}

const mappingSourceLabelMap: Record<string, string> = {
  url_import: 'URL 导入',
  match_confirm: '匹配确认沉淀',
  model_db_import: '型号库导入',
  manual: '人工维护',
  '': '未标记来源',
}

const percent = (part: number, total: number) => (total > 0 ? Math.round((part / total) * 1000) / 10 : 0)
const progressPercent = (part: number, total: number) => Math.min(100, percent(part, total))
const unprocessed = (row: ProgressRow) => Math.max(row.dispatched - row.processed, 0)
const notTaskCreated = (row: ProgressRow) => Math.max(row.dispatched - row.task_created, 0)
const taskPercent = (row: ProgressRow) => progressPercent(row.processed, row.task_created)
const overallPercent = (row: ProgressRow) => progressPercent(row.processed, row.dispatched)
// 匹配进度只统计自动处理；人工/模型确认、人工排除及来源未明均不计入。
type AutomaticProgress = Pick<ProgressRow, 'url_matched' | 'auto_matched' | 'auto_excluded_ignored' | 'system_filtered'>
const automaticallyProcessed = (row: AutomaticProgress) => row.url_matched + row.auto_matched
  + (row.auto_excluded_ignored ?? 0) + (row.system_filtered ?? 0)
const matchPercent = (row: ProgressRow) => progressPercent(automaticallyProcessed(row), row.dispatched)
type ExclusionProgress = Pick<ProgressRow, 'excluded_ignored' | 'manual_excluded_ignored' | 'auto_excluded_ignored' | 'unknown_excluded_ignored'>
const unknownExcluded = (row: ExclusionProgress) => row.unknown_excluded_ignored
  ?? Math.max(row.excluded_ignored - (row.manual_excluded_ignored ?? 0) - (row.auto_excluded_ignored ?? 0), 0)
const exclusionSources = (row: ExclusionProgress) => {
  const manual = row.manual_excluded_ignored ?? 0
  const auto = row.auto_excluded_ignored ?? 0
  const unknown = unknownExcluded(row)
  return `人工 ${manual.toLocaleString()} · 自动 ${auto.toLocaleString()}${unknown > 0 ? ` · 来源未明 ${unknown.toLocaleString()}` : ''}`
}
const autoMatched = (row: ProgressRow) => row.url_matched + row.auto_matched
const formatMonth = (value: number | null | undefined) => (
  value ? `${Math.floor(value / 100)}-${String(value % 100).padStart(2, '0')}` : '-'
)

const renderStatus = (status: string) => {
  const info = statusLabelMap[status] ?? { label: status, color: 'default' }
  return <Tag color={info.color}>{info.label}</Tag>
}

const progressColumns: ColumnsType<ProgressRow> = [
  {
    title: '月份', dataIndex: 'month', width: 100, fixed: 'left',
    sorter: (a, b) => a.month - b.month, defaultSortOrder: 'descend',
    render: (v: number) => formatMonth(v),
  },
  {
    title: '品类', dataIndex: 'category_name', width: 150, fixed: 'left',
    render: (_: string, row) => row.category_name || row.category_code || '未分类',
  },
  {
    title: '平台', dataIndex: 'platform', width: 110,
    render: (v: string | null) => (v === 'all'
      ? <Tag color="blue">全部平台</Tag>
      : v ? platformLabelMap[v] ?? v : '未区分'),
  },
  {
    title: '分发条数', dataIndex: 'dispatched', width: 110,
    sorter: (a, b) => a.dispatched - b.dispatched,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '已入任务条数', dataIndex: 'task_created', width: 130,
    sorter: (a, b) => a.task_created - b.task_created,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '清洗任务数', dataIndex: 'task_count', width: 120,
    sorter: (a, b) => a.task_count - b.task_count,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '未入任务条数', key: 'not_task_created', width: 130,
    sorter: (a, b) => notTaskCreated(a) - notTaskCreated(b),
    render: (_: unknown, row) => (
      <Text type={notTaskCreated(row) > 0 ? 'warning' : undefined}>{notTaskCreated(row).toLocaleString()}</Text>
    ),
  },
  {
    title: '已清理', dataIndex: 'processed', width: 110,
    sorter: (a, b) => a.processed - b.processed,
    render: (v: number) => <Text type="success">{v.toLocaleString()}</Text>,
  },
  {
    title: '未清理', key: 'unprocessed', width: 100,
    sorter: (a, b) => unprocessed(a) - unprocessed(b),
    render: (_: unknown, row) => unprocessed(row).toLocaleString(),
  },
  {
    title: '任务清洗进度', key: 'task_rate', width: 160,
    sorter: (a, b) => taskPercent(a) - taskPercent(b),
    render: (_: unknown, row) => (row.task_created > 0
      ? <Progress percent={taskPercent(row)} size="small" />
      : <Text type="secondary">未入任务</Text>),
  },
  {
    title: '整体清洗进度', key: 'overall_rate', width: 160,
    sorter: (a, b) => overallPercent(a) - overallPercent(b),
    render: (_: unknown, row) => (row.dispatched > 0
      ? <Progress percent={overallPercent(row)} size="small" />
      : <Text type="secondary">无分发数据</Text>),
  },
  {
    title: '自动已处理', key: 'automatic_processed', width: 130,
    sorter: (a, b) => automaticallyProcessed(a) - automaticallyProcessed(b),
    render: (_: unknown, row) => <Text type="success">{automaticallyProcessed(row).toLocaleString()}</Text>,
  },
  {
    title: '匹配进度（自动）', key: 'match_rate', width: 160,
    sorter: (a, b) => matchPercent(a) - matchPercent(b),
    render: (_: unknown, row) => (row.dispatched > 0
      ? <Progress percent={matchPercent(row)} size="small" />
      : <Text type="secondary">无分发数据</Text>),
  },
  {
    title: '待处理', dataIndex: 'pending', width: 100,
    sorter: (a, b) => a.pending - b.pending,
    render: (v: number) => <Text type={v > 0 ? 'warning' : undefined}>{v.toLocaleString()}</Text>,
  },
  {
    title: '自动匹配', key: 'auto_matched', width: 110,
    sorter: (a, b) => autoMatched(a) - autoMatched(b),
    render: (_: unknown, row) => autoMatched(row).toLocaleString(),
  },
  {
    title: '人工/模型确认', dataIndex: 'confirmed', width: 110,
    sorter: (a, b) => a.confirmed - b.confirmed,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '排除 / 忽略（来源）', dataIndex: 'excluded_ignored', width: 250,
    sorter: (a, b) => a.excluded_ignored - b.excluded_ignored,
    render: (v: number, row) => <Space direction="vertical" size={0}><Text>{v.toLocaleString()}</Text><Text type="secondary">{exclusionSources(row)}</Text></Space>,
  },
  {
    title: '系统过滤', dataIndex: 'system_filtered', width: 110,
    sorter: (a, b) => (a.system_filtered ?? 0) - (b.system_filtered ?? 0),
    render: (v: number | undefined) => (v ?? 0).toLocaleString(),
  },
  {
    title: '已转出', dataIndex: 'transferred_out', width: 100,
    sorter: (a, b) => (a.transferred_out ?? 0) - (b.transferred_out ?? 0),
    render: (v: number | undefined) => (v ?? 0).toLocaleString(),
  },
  {
    title: '已发布', dataIndex: 'published', width: 100,
    sorter: (a, b) => a.published - b.published,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '最后处理时间', dataIndex: 'last_processed_at', width: 170,
    sorter: (a, b) => (a.last_processed_at ?? '').localeCompare(b.last_processed_at ?? ''),
    render: (v: string | null) => v || '-',
  },
  {
    title: '处理完成时间', dataIndex: 'completed_at', width: 170, fixed: 'right',
    render: (v: string | null) => v
      ? <Tag color="green">{v}</Tag>
      : <Text type="secondary">未完成</Text>,
  },
]

const categoryColumns: ColumnsType<CategoryRow> = [
  { title: '月份', dataIndex: 'month', width: 100, render: (v: string | null) => v || '-' },
  {
    title: '品类', dataIndex: 'category_name', width: 160,
    render: (_: string | null, row) => row.category_name || row.category_code || '-',
  },
  {
    title: '平台', dataIndex: 'platform', width: 90,
    render: (v: string | null) => (v ? platformLabelMap[v] ?? v : '未区分'),
  },
  { title: '任务数', dataIndex: 'tasks', width: 80, sorter: (a, b) => a.tasks - b.tasks },
  {
    title: '匹配条数', dataIndex: 'total', width: 110,
    sorter: (a, b) => a.total - b.total, defaultSortOrder: 'descend',
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '已匹配', dataIndex: 'publishable', width: 110,
    sorter: (a, b) => a.publishable - b.publishable,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: 'URL 匹配', dataIndex: 'url_matched', width: 110,
    render: (v: number) => v.toLocaleString(),
  },
  {
    title: '待处理', dataIndex: 'actionable', width: 110,
    sorter: (a, b) => a.actionable - b.actionable,
    render: (v: number) => <Text type={v > 0 ? 'warning' : undefined}>{v.toLocaleString()}</Text>,
  },
  {
    title: '匹配率', key: 'rate', width: 160,
    sorter: (a, b) => percent(a.publishable, a.total) - percent(b.publishable, b.total),
    render: (_: unknown, row) => (row.total > 0
      ? <Progress percent={percent(row.publishable, row.total)} size="small" />
      : <Text type="secondary">无数据</Text>),
  },
]

const monthlyColumns: ColumnsType<MonthlyRow> = [
  { title: '月份', dataIndex: 'month', width: 100 },
  { title: '上传文件', dataIndex: 'upload_files', width: 100 },
  { title: '上传行数', dataIndex: 'upload_rows', width: 130, render: (v: number) => v.toLocaleString() },
  { title: '新建清洗任务', dataIndex: 'tasks_created', width: 120 },
  { title: '进入清洗行数', dataIndex: 'rows_in', width: 130, render: (v: number) => v.toLocaleString() },
  { title: '人工处理条数（近似）', dataIndex: 'manual_reviewed', width: 160, render: (v: number) => v.toLocaleString() },
]

const sourceColumns: ColumnsType<SourceRow> = [
  { title: '匹配来源', dataIndex: 'source', width: 160, render: (v: string) => sourceLabelMap[v] ?? v },
  { title: '状态', dataIndex: 'status', width: 120, render: renderStatus },
  { title: '条数', dataIndex: 'count', width: 120, render: (v: number) => v.toLocaleString() },
]

export default function PlatformStatsPage() {
  const { data, loading, refresh } = useRequest(getPlatformStatsOverview)
  const [liveProgress, setLiveProgress] = useState<PlatformStatsProgress | null>(null)
  const [liveProgressAt, setLiveProgressAt] = useState<string | null>(null)
  const [categoryFilter, setCategoryFilter] = useState<string>()
  const [platformFilter, setPlatformFilter] = useState<string>()
  const [monthFilter, setMonthFilter] = useState<string>()
  // undefined 表示全选，异步加载及刷新后新增的品类也会自动选中；[] 表示清空。
  const [progressCategoryFilter, setProgressCategoryFilter] = useState<string[] | undefined>(DEFAULT_PROGRESS_CATEGORY_CODES)
  const [progressPlatformView, setProgressPlatformView] = useState<string>('all')
  const [progressMonthFilter, setProgressMonthFilter] = useState<number>()
  const [progressPeriodType, setProgressPeriodType] = useState<'month' | 'week'>('month')
  const [progressWeek, setProgressWeek] = useState<number | undefined>()
  const progress = data?.progress ?? liveProgress
  const progressAt = data?.progress_at ?? liveProgressAt

  const progressTableColumns = useMemo<ColumnsType<ProgressRow>>(() => {
    const cleanHref = (row: ProgressRow) => {
      const params = new URLSearchParams()
      if (row.category_code) params.set('category_code', row.category_code)
      params.set('month', String(row.month))
      if (row.platform && row.platform !== 'all') params.set('platform', row.platform)
      return `/clean?${params.toString()}`
    }
    return [
      { title: '周次', dataIndex: 'week_of_month', width: 85, render: (v: number) => formatWeek(v) },
      ...progressColumns,
      {
        title: '操作',
        key: 'action',
        width: 110,
        fixed: 'right',
        render: (_: unknown, row: ProgressRow) => (
          <Button
            type="link"
            size="small"
            href={cleanHref(row)}
            target="_blank"
            rel="noopener noreferrer"
          >
            查看清洗
          </Button>
        ),
      },
    ]
  }, [])

  // 处理进度由后端后台聚合；缓存未就绪时轮询轻量接口，避免阻塞整页
  useEffect(() => {
    if (!data || progress) return
    let cancelled = false
    const tick = () => {
      getPlatformStatsProgress()
        .then(res => {
          if (!cancelled && res.ready && res.progress) {
            setLiveProgress(res.progress)
            setLiveProgressAt(res.computed_at)
          }
        })
        .catch(() => {})
    }
    tick()
    const timer = window.setInterval(tick, 5000)
    return () => {
      cancelled = true
      window.clearInterval(timer)
    }
  }, [data, progress])

  const categoryOptions = useMemo(() => {
    const options = new Map<string, string>()
    for (const row of data?.categories ?? []) {
      const value = row.category_code ?? ''
      if (!options.has(value)) options.set(value, row.category_name || row.category_code || '未分类')
    }
    return Array.from(options, ([value, label]) => ({ value, label }))
      .sort((a, b) => a.label.localeCompare(b.label, 'zh-CN'))
  }, [data?.categories])

  const platformOptions = useMemo(() => {
    const values = new Set((data?.categories ?? []).map(row => row.platform ?? ''))
    return Array.from(values, value => ({
      value,
      label: value ? platformLabelMap[value] ?? value : '未区分',
    }))
  }, [data?.categories])

  const monthOptions = useMemo(() => {
    const values = new Set((data?.categories ?? []).map(row => row.month ?? ''))
    return Array.from(values, value => ({ value, label: value || '未知' }))
      .sort((a, b) => b.value.localeCompare(a.value))
  }, [data?.categories])

  const progressCategoryOptions = useMemo(() => {
    const options = new Map<string, string>()
    for (const row of progress?.categories ?? []) {
      const value = row.category_code ?? ''
      if (!options.has(value)) options.set(value, row.category_name || row.category_code || '未分类')
    }
    return Array.from(options, ([value, label]) => ({ value, label }))
      .sort((a, b) => a.label.localeCompare(b.label, 'zh-CN'))
  }, [progress?.categories])

  const progressPlatformOptions = useMemo(() => {
    const values = new Set((progress?.categories ?? []).map(row => row.platform ?? ''))
    return Array.from(values, value => ({
      value,
      label: value ? platformLabelMap[value] ?? value : '未区分',
    }))
  }, [progress?.categories])

  const progressMonthOptions = useMemo(
    () => (progress?.months ?? []).map(item => ({
      value: item.month,
      label: formatMonth(item.month),
    })),
    [progress?.months],
  )

  const filteredCategories = useMemo(
    () => (data?.categories ?? []).filter(row => (
      (categoryFilter === undefined || (row.category_code ?? '') === categoryFilter)
      && (platformFilter === undefined || (row.platform ?? '') === platformFilter)
      && (monthFilter === undefined || (row.month ?? '') === monthFilter)
    )),
    [data?.categories, categoryFilter, platformFilter, monthFilter],
  )

  const filteredProgress = useMemo(() => {
    const rows = (progress?.categories ?? []).filter(row => (
      (progressMonthFilter === undefined || row.month === progressMonthFilter)
      && (Boolean(row.week_of_month) === (progressPeriodType === 'week'))
      && (progressWeek === undefined || row.week_of_month === progressWeek)
      && (progressCategoryFilter === undefined || progressCategoryFilter.includes(row.category_code ?? ''))
    ))
    if (progressPlatformView !== 'all') {
      return rows.filter(row => (row.platform ?? '') === progressPlatformView)
    }
    const grouped = new Map<string, ProgressRow>()
    for (const row of rows) {
      const key = `${row.month}-${row.category_code ?? ''}-${row.week_of_month ?? 0}`
      const existing = grouped.get(key)
      if (!existing) {
        grouped.set(key, { ...row, platform: 'all', unknown_excluded_ignored: unknownExcluded(row) })
        continue
      }
      existing.dispatched += row.dispatched
      existing.task_created += row.task_created
      existing.task_count += row.task_count
      existing.processed += row.processed
      existing.matched += row.matched
      existing.url_matched += row.url_matched
      existing.auto_matched += row.auto_matched
      existing.confirmed += row.confirmed
      existing.excluded_ignored += row.excluded_ignored
      existing.manual_excluded_ignored = (existing.manual_excluded_ignored ?? 0) + (row.manual_excluded_ignored ?? 0)
      existing.auto_excluded_ignored = (existing.auto_excluded_ignored ?? 0) + (row.auto_excluded_ignored ?? 0)
      existing.unknown_excluded_ignored = (existing.unknown_excluded_ignored ?? 0) + unknownExcluded(row)
      existing.system_filtered = (existing.system_filtered ?? 0) + (row.system_filtered ?? 0)
      existing.transferred_out = (existing.transferred_out ?? 0) + (row.transferred_out ?? 0)
      existing.pending += row.pending
      existing.published += row.published
      if (row.last_processed_at && (!existing.last_processed_at || row.last_processed_at > existing.last_processed_at)) {
        existing.last_processed_at = row.last_processed_at
      }
    }
    return Array.from(grouped.values(), row => ({
      ...row,
      completed_at: row.dispatched > 0 && row.processed >= row.dispatched ? row.last_processed_at : null,
    }))
  }, [
    progress?.categories,
    progressMonthFilter,
    progressCategoryFilter,
    progressPlatformView,
    progressPeriodType, progressWeek,
  ])

  const progressTotals = useMemo(() => filteredProgress.reduce(
    (acc, row) => ({
      dispatched: acc.dispatched + row.dispatched,
      task_created: acc.task_created + row.task_created,
      task_count: acc.task_count + row.task_count,
      processed: acc.processed + row.processed,
      matched: acc.matched + row.matched,
      url_matched: acc.url_matched + row.url_matched,
      auto_matched: acc.auto_matched + row.auto_matched,
      auto_excluded_ignored: acc.auto_excluded_ignored + (row.auto_excluded_ignored ?? 0),
      system_filtered: acc.system_filtered + (row.system_filtered ?? 0),
      transferred_out: acc.transferred_out + (row.transferred_out ?? 0),
      pending: acc.pending + row.pending,
    }),
    { dispatched: 0, task_created: 0, task_count: 0, processed: 0, matched: 0, url_matched: 0, auto_matched: 0, auto_excluded_ignored: 0, system_filtered: 0, transferred_out: 0, pending: 0 },
  ), [filteredProgress])

  const monthOverview: ProgressSummary | null = progress
    ? (progressMonthFilter === undefined
      ? progress
      : (progress.months ?? []).find(item => item.month === progressMonthFilter)
        ?? {
          uploaded_rows: null,
          dispatchable: 0,
          task_created: 0,
          task_count: 0,
          not_task_created: 0,
          processed: 0,
          not_processed: 0,
          matched: 0,
          url_matched: 0,
          auto_matched: 0,
          confirmed: 0,
          excluded_ignored: 0,
          manual_excluded_ignored: 0, auto_excluded_ignored: 0, unknown_excluded_ignored: 0,
          system_filtered: 0,
          transferred_out: 0,
          pending: 0,
          task_no_result: 0,
          published: 0,
        })
    : null
  const overview = useMemo(() => {
    if (!monthOverview || !progress) return monthOverview
    if (progressCategoryFilter === undefined && progressPeriodType === 'month' && progressWeek === undefined
      && !progress.categories.some(row => row.week_of_month)) return monthOverview
    // 总览只受月份、品类影响；平台选择仍用于明细的聚合/拆分视图。
    const months = new Map<number, ProgressSummary>()
    for (const row of progress.categories) {
      if ((progressMonthFilter !== undefined && row.month !== progressMonthFilter)
        || (progressCategoryFilter !== undefined && !progressCategoryFilter.includes(row.category_code ?? ''))
        || (Boolean(row.week_of_month) !== (progressPeriodType === 'week'))
        || (progressWeek !== undefined && row.week_of_month !== progressWeek)) continue
      const acc = months.get(row.month) ?? {
        uploaded_rows: monthOverview.uploaded_rows,
        dispatchable: 0, task_created: 0, task_count: 0, not_task_created: 0,
        processed: 0, not_processed: 0, matched: 0, url_matched: 0, auto_matched: 0,
        confirmed: 0, excluded_ignored: 0, manual_excluded_ignored: 0, auto_excluded_ignored: 0, unknown_excluded_ignored: 0, system_filtered: 0, transferred_out: 0,
        pending: 0, task_no_result: 0, published: 0,
      }
      acc.dispatchable += row.dispatched
      for (const key of ['task_created', 'task_count', 'processed', 'matched', 'url_matched',
        'auto_matched', 'confirmed', 'excluded_ignored', 'manual_excluded_ignored', 'auto_excluded_ignored', 'unknown_excluded_ignored', 'system_filtered', 'transferred_out',
        'pending', 'published'] as const) {
        acc[key] = (acc[key] ?? 0) + (key === 'unknown_excluded_ignored'
          ? unknownExcluded(row)
          : (row[key] ?? 0))
      }
      months.set(row.month, acc)
    }
    const totals = {
      uploaded_rows: monthOverview.uploaded_rows,
      dispatchable: 0, task_created: 0, task_count: 0, not_task_created: 0,
      processed: 0, not_processed: 0, matched: 0, url_matched: 0, auto_matched: 0,
      confirmed: 0, excluded_ignored: 0, manual_excluded_ignored: 0, auto_excluded_ignored: 0, unknown_excluded_ignored: 0, system_filtered: 0, transferred_out: 0,
      pending: 0, task_no_result: 0, published: 0,
    }
    for (const acc of months.values()) {
      // 与接口口径一致：先按月计算差额，再跨月求和。
      acc.not_task_created = Math.max(acc.dispatchable - acc.task_created, 0)
      acc.not_processed = Math.max(acc.dispatchable - acc.processed, 0)
      acc.task_no_result = Math.max(acc.task_created - acc.processed - acc.pending, 0)
      for (const key of Object.keys(totals) as (keyof typeof totals)[]) {
        if (key !== 'uploaded_rows') totals[key] += acc[key] ?? 0
      }
    }
    return totals
  }, [monthOverview, progress, progressCategoryFilter, progressMonthFilter, progressPeriodType, progressWeek])

  if (!data) {
    return <Card loading={loading} />
  }

  const { upload, clean, match, assets } = data
  const automatedRate = percent(match.auto_matched, match.total)
  const publishableRate = percent(match.publishable, match.total)
  const finishedRate = percent(clean.clean_finished, clean.task_total)
  const completionRate = overview ? progressPercent(overview.processed, overview.dispatchable) : 0
  const matchingRate = overview ? progressPercent(automaticallyProcessed(overview), overview.dispatchable) : 0
  const selectedProgressCategories = progressCategoryOptions
    .filter(option => progressCategoryFilter === undefined || progressCategoryFilter.includes(option.value))
    .map(option => option.value)
  const allProgressCategoriesSelected = progressCategoryFilter === undefined
    || (progressCategoryOptions.length > 0 && selectedProgressCategories.length === progressCategoryOptions.length)
  const progressCategorySelect = (
    <Select
      aria-label="筛选处理进度品类"
      mode="multiple"
      allowClear
      showSearch
      style={{ width: 240 }}
      placeholder="请选择品类"
      optionFilterProp="label"
      maxTagCount={0}
      maxTagPlaceholder={() => allProgressCategoriesSelected
        ? `全部品类（${progressCategoryOptions.length}）`
        : `已选 ${selectedProgressCategories.length} 个品类`}
      value={selectedProgressCategories}
      options={progressCategoryOptions}
      onChange={(values: string[]) => setProgressCategoryFilter(
        progressCategoryOptions.length > 0 && values.length === progressCategoryOptions.length
          ? undefined : values,
      )}
      dropdownRender={menu => (
        <>
          <div style={{ padding: '8px 12px', borderBottom: '1px solid #f0f0f0' }}>
            <Checkbox
              checked={allProgressCategoriesSelected}
              indeterminate={!allProgressCategoriesSelected && selectedProgressCategories.length > 0}
              onChange={event => setProgressCategoryFilter(event.target.checked ? undefined : [])}
            >
              全选品类
            </Checkbox>
          </div>
          {menu}
        </>
      )}
    />
  )

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Alert
        type="info"
        showIcon
        message="口径说明"
        description="总览与明细均按「分发条目」统计（同一商品分发到多个品类会分别计数）：值得分发 = 最新一次已完成分发批次中命中规则的条目；已清理 = 自动匹配 + 人工/模型确认 + 已排除/忽略 + 系统过滤。系统过滤表示已按清洗规则或干扰链接库排除，计入处理进度和自动匹配进度；已恢复或已有匹配结果的条目不重复计入系统过滤，重复数据不按差额推算为过滤。自动匹配 = URL 精准匹配 + 其他自动匹配，人工/模型确认单独计数。匹配进度（自动）=（自动匹配 + 自动排除/忽略 + 系统自动过滤）÷ 所选品类分发条数；人工/模型确认、人工排除/忽略、来源未明和已转出不计入。对账关系：值得分发 = 已入任务条数 + 未入任务条数 = 已清理 + 未清理；已入任务条数 = 已清理 + 当前待处理 + 已入任务未出结果。任务相关数字按数据条目计数，清洗页「任务总数」按清洗任务个数计数。已发布为任务级发布行数，不与条目相加。明细可切换平台聚合或拆分；最后处理时间包括匹配结果更新时间和系统过滤时间。时间按北京时间统计；处理进度后台定时刷新，最多延迟约 5 分钟。"
        action={
          <Space direction="vertical" align="end">
            <Button icon={<ReloadOutlined />} loading={loading} onClick={refresh}>刷新</Button>
            <Text type="secondary">统计时间：{data.generated_at}</Text>
            <Text type="secondary">处理进度统计时间：{progressAt ?? '统计中，稍后自动刷新'}</Text>
            <Text type="secondary">入库行数 / 历史对照每小时刷新：{data.slow_counts_at ?? '统计中，稍后刷新'}</Text>
          </Space>
        }
      />

      {progress && overview ? (
        <>
      <Card
        title={progressMonthFilter === undefined ? '处理进度总览' : `处理进度总览（${formatMonth(progressMonthFilter)}）`}
        extra={(
          <Space wrap>
            <DataPeriodFilter value={progressPeriodType} week={progressWeek} onChange={(value, week) => { setProgressPeriodType(value); setProgressWeek(week) }} />
            {progressCategorySelect}
            <Select
              allowClear
              style={{ width: 160 }}
              placeholder="全部月份"
              value={progressMonthFilter}
              options={progressMonthOptions}
              onChange={setProgressMonthFilter}
            />
          </Space>
        )}
      >
        <Row gutter={16}>
          <Col span={6}>
            <Statistic
              title={allProgressCategoriesSelected ? '上传入库数据总量（全部粒度）' : '上传入库数据总量（全部品类、全部粒度）'}
              value={overview.uploaded_rows ?? '统计中…'}
              suffix={overview.uploaded_rows == null ? undefined : '条'}
            />
            {progressMonthFilter === undefined && (
              <Text type="secondary">上传文件行数 {upload.file_rows.toLocaleString()}，去重拦截 {upload.dedup_skipped_rows.toLocaleString()}</Text>
            )}
          </Col>
          <Col span={6}>
            <Statistic title="值得分发（分发条目）" value={overview.dispatchable} suffix="条" />
          </Col>
          <Col span={6}>
            <Statistic title="已清理" value={overview.processed} suffix="条" valueStyle={{ color: '#3f8600' }} />
          </Col>
          <Col span={6}>
            <Statistic
              title="清理占比"
              value={completionRate}
              suffix="%"
              valueStyle={{ color: completionRate >= 100 ? '#3f8600' : '#1677ff' }}
            />
          </Col>
        </Row>
        <div style={{ marginTop: 20 }}>
          <Space wrap style={{ width: '100%', justifyContent: 'space-between' }}>
            <Text strong>处理进度</Text>
            <Text>{completionRate}% · 已清理 {overview.processed.toLocaleString()} / 分发 {overview.dispatchable.toLocaleString()}</Text>
          </Space>
          <Progress aria-label="处理进度" percent={completionRate} showInfo={false} />
        </div>
        <div style={{ marginTop: 12 }}>
          <Space wrap style={{ width: '100%', justifyContent: 'space-between' }}>
            <Text strong>匹配进度（自动）</Text>
            <Text>{matchingRate}% · 自动已处理 {automaticallyProcessed(overview).toLocaleString()} / 分发 {overview.dispatchable.toLocaleString()}</Text>
          </Space>
          <Progress aria-label="匹配进度" percent={matchingRate} showInfo={false} strokeColor="#13c2c2" />
          <Text type="secondary">匹配进度 =（自动匹配 + 自动排除/忽略 + 系统自动过滤）÷ 所选品类分发条数；人工处理不计入。</Text>
        </div>
        <Row gutter={16} style={{ marginTop: 16 }}>
          <Col span={6}>
            <Statistic title="已入任务条数" value={overview.task_created} />
            <Text type="secondary">共 {overview.task_count.toLocaleString()} 个清洗任务</Text>
          </Col>
          <Col span={6}><Statistic title="未入任务条数" value={overview.not_task_created} valueStyle={{ color: '#d48806' }} /></Col>
          <Col span={6}>
            <Statistic title="自动匹配" value={overview.url_matched + overview.auto_matched} valueStyle={{ color: '#3f8600' }} />
            <Text type="secondary">
              URL 精准 {overview.url_matched.toLocaleString()} + 自动 {overview.auto_matched.toLocaleString()}
            </Text>
          </Col>
          <Col span={6}>
            <Statistic title="人工/模型确认" value={overview.confirmed} />
            <Text type="secondary">人工选定型号，单独计数</Text>
          </Col>
        </Row>
        <Row gutter={16} style={{ marginTop: 8 }}>
          <Col flex="1"><Statistic title="已排除 / 忽略" value={overview.excluded_ignored} /><Text type="secondary">{exclusionSources(overview)}</Text></Col>
          <Col flex="1"><Statistic title="系统过滤" value={overview.system_filtered ?? 0} /><Text type="secondary">系统自动：清洗规则 / 干扰链接</Text></Col>
          <Col flex="1"><Statistic title="已转出" value={overview.transferred_out ?? 0} /></Col>
          <Col flex="1"><Statistic title="当前待处理" value={overview.pending} valueStyle={{ color: '#d48806' }} /></Col>
          <Col flex="1"><Statistic title="已入任务未出结果" value={overview.task_no_result} valueStyle={{ color: '#d48806' }} /></Col>
          <Col flex="1"><Statistic title="未清理" value={overview.not_processed} valueStyle={{ color: '#d48806' }} /></Col>
        </Row>
        <Text type="secondary" style={{ display: 'block', marginTop: 12 }}>
          对账关系：值得分发 = 已入任务条数 + 未入任务条数 = 已清理 + 未清理；已入任务条数 = 已清理 + 当前待处理 + 已入任务未出结果；已清理 = 自动匹配 + 人工/模型确认 + 已排除 / 忽略 + 系统过滤 + 已转出。已转出表示已移交其他任务，后续在目标任务继续处理。
        </Text>
        <Text type="secondary" style={{ display: 'block', marginTop: 4 }}>
          已发布到分析库：{overview.published.toLocaleString()} 行（任务级发布行数，不参与上方条目对账）。
        </Text>
      </Card>

      <Card title="处理进度明细（月份 / 品类 / 平台）">
        <Space wrap style={{ marginBottom: 16 }}>
          <Select
            allowClear
            style={{ width: 150 }}
            placeholder="全部月份"
            value={progressMonthFilter}
            options={progressMonthOptions}
            onChange={setProgressMonthFilter}
          />
          {progressCategorySelect}
          <Select
            style={{ width: 170 }}
            value={progressPlatformView}
            options={[{ value: 'all', label: '全部平台（聚合）' }, ...progressPlatformOptions]}
            onChange={setProgressPlatformView}
          />
        </Space>
        <Row gutter={[16, 16]} style={{ marginBottom: 16 }}>
          <Col xs={12} md={6} xl={3}><Statistic title="分发条数" value={progressTotals.dispatched} /></Col>
          <Col xs={12} md={6} xl={3}><Statistic title="已入任务条数" value={progressTotals.task_created} /></Col>
          <Col xs={12} md={6} xl={3}><Statistic title="清洗任务数" value={progressTotals.task_count} /></Col>
          <Col xs={12} md={6} xl={3}>
            <Statistic
              title="未入任务条数"
              value={Math.max(progressTotals.dispatched - progressTotals.task_created, 0)}
              valueStyle={{ color: '#d48806' }}
            />
          </Col>
          <Col xs={12} md={6} xl={3}><Statistic title="已清理" value={progressTotals.processed} valueStyle={{ color: '#3f8600' }} /></Col>
          <Col xs={12} md={6} xl={3}>
            <Statistic
              title="未清理"
              value={Math.max(progressTotals.dispatched - progressTotals.processed, 0)}
              valueStyle={{ color: '#d48806' }}
            />
          </Col>
          <Col xs={12} md={6} xl={3}><Statistic title="当前待处理" value={progressTotals.pending} valueStyle={{ color: '#d48806' }} /></Col>
          <Col xs={12} md={6} xl={3}>
            <Statistic
              title="整体清洗进度"
              value={progressPercent(progressTotals.processed, progressTotals.dispatched)}
              suffix="%"
            />
          </Col>
        </Row>
        <Row gutter={16} align="middle" style={{ marginBottom: 16 }}>
          <Col span={6}>
            <Statistic title="自动已处理" value={automaticallyProcessed(progressTotals)} valueStyle={{ color: '#3f8600' }} />
          </Col>
          <Col span={6}>
            <Statistic title="匹配进度（自动）" value={progressPercent(automaticallyProcessed(progressTotals), progressTotals.dispatched)} suffix="%" />
          </Col>
          <Col span={12}>
            <Text type="secondary">自动已处理 {automaticallyProcessed(progressTotals).toLocaleString()} / 分发 {progressTotals.dispatched.toLocaleString()}</Text>
            <Progress aria-label="明细匹配进度" percent={progressPercent(automaticallyProcessed(progressTotals), progressTotals.dispatched)} showInfo={false} strokeColor="#13c2c2" />
          </Col>
        </Row>
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message="口径提示"
          description="匹配进度（自动）=（URL 精准匹配 + 其他自动匹配 + 自动排除/忽略 + 系统自动过滤）÷ 所选品类分发条数；人工/模型确认、人工排除/忽略、来源未明和已转出均不计入。排除/忽略按当前记录的人工、自动来源拆分，旧记录来源缺失或冲突时显示「来源未明」；系统过滤由清洗规则或干扰链接自动产生。此处「已入任务条数 / 未入任务条数」按分发条目计数；清洗页的「任务总数」按清洗任务个数计数，两者不是同一口径。对照清洗页时请选择相同品类 + 月份 + 平台范围。"
        />
        <Table
          dataSource={filteredProgress}
          columns={progressTableColumns}
          rowKey={row => `${row.month}-${row.category_code ?? ''}-${row.platform ?? ''}-${row.week_of_month ?? 0}`}
          size="small"
          scroll={{ x: 2720 }}
          pagination={{ pageSize: 20, showSizeChanger: true }}
        />
      </Card>
        </>
      ) : (
        <>
          <Card title="处理进度总览" loading />
          <Card title="处理进度明细（月份 / 品类 / 平台）" loading />
        </>
      )}

      <Collapse
        items={[
          {
            key: 'upload-clean-match',
            label: '上传 / 清洗 / 匹配详情',
            children: (
              <Space direction="vertical" size={16} style={{ width: '100%' }}>
                <Card title="数据上传" size="small">
                  <Row gutter={16}>
                    <Col span={6}><Statistic title="上传文件数" value={upload.file_count} /></Col>
                    <Col span={6}><Statistic title="上传数据行数" value={upload.file_rows} /></Col>
                    <Col span={6}><Statistic title="实际入库行数" value={upload.raw_rows ?? '统计中…'} valueStyle={{ color: '#3f8600' }} /></Col>
                    <Col span={6}><Statistic title="去重拦截行数" value={upload.dedup_skipped_rows} /></Col>
                  </Row>
                  <Text type="secondary">
                    首次上传：{upload.first_uploaded_at ?? '-'}　最近上传：{upload.last_uploaded_at ?? '-'}
                  </Text>
                </Card>

                <Card title="清洗任务" size="small">
                  <Row gutter={16}>
                    <Col span={4}><Statistic title="有效任务" value={clean.task_total} /></Col>
                    <Col span={4}>
                      <Statistic title="清洗完成" value={clean.clean_finished} valueStyle={{ color: '#3f8600' }} suffix={<Text type="secondary" style={{ fontSize: 14 }}>{finishedRate}%</Text>} />
                    </Col>
                    <Col span={4}><Statistic title="仍有待处理" value={clean.has_pending} valueStyle={{ color: '#d48806' }} /></Col>
                    <Col span={4}><Statistic title="处理中 / 失败" value={`${clean.processing} / ${clean.failed}`} /></Col>
                    <Col span={4}><Statistic title="已发布任务" value={clean.published_tasks} /></Col>
                    <Col span={4}><Statistic title="发布到分析库行数" value={clean.published_rows} /></Col>
                  </Row>
                  <Row gutter={16} style={{ marginTop: 16 }}>
                    <Col span={6}><Statistic title="进入清洗行数" value={clean.row_in} /></Col>
                    <Col span={6}><Statistic title="清洗后行数" value={clean.row_out} /></Col>
                    <Col span={6}><Statistic title="过滤行数" value={clean.row_filtered} /></Col>
                    <Col span={6}><Statistic title="已删除任务" value={clean.archived} valueStyle={{ color: '#8c8c8c' }} /></Col>
                  </Row>
                </Card>

                <Card title="匹配数据" size="small">
                  <Row gutter={16}>
                    <Col span={6}><Statistic title="匹配条数" value={match.total} /></Col>
                    <Col span={6}>
                      <Statistic title="已匹配" value={match.publishable} valueStyle={{ color: '#3f8600' }} suffix={<Text type="secondary" style={{ fontSize: 14 }}>{publishableRate}%</Text>} />
                    </Col>
                    <Col span={6}><Statistic title="已匹配（商品去重）" value={match.publishable_distinct} /></Col>
                    <Col span={6}><Statistic title="系统自动匹配率" value={automatedRate} suffix="%" /></Col>
                  </Row>
                  <Row gutter={16} style={{ marginTop: 16 }}>
                    <Col span={4}><Statistic title="URL 精准匹配" value={match.url_matched} /></Col>
                    <Col span={4}><Statistic title="自动匹配" value={match.matched} /></Col>
                    <Col span={4}><Statistic title="人工/模型确认" value={match.confirmed} /></Col>
                    <Col span={4}><Statistic title="排除 / 忽略" value={match.excluded + match.ignored} /></Col>
                    <Col span={4}><Statistic title="待匹配" value={match.pending} valueStyle={{ color: '#d48806' }} /></Col>
                    <Col span={4}><Statistic title="URL 待确认 / 争议" value={`${match.text_only.toLocaleString()} / ${match.disputed.toLocaleString()}`} valueStyle={{ color: '#d48806' }} /></Col>
                  </Row>
                  <Progress
                    style={{ marginTop: 16 }}
                    percent={publishableRate}
                    success={{ percent: percent(match.url_matched, match.total) }}
                    format={() => `${publishableRate}%`}
                  />
                  <Text type="secondary">深绿：URL 精准匹配占比；浅色：已匹配总占比</Text>
                </Card>
              </Space>
            ),
          },
          {
            key: 'category-monthly',
            label: '品类 / 平台明细（按月）',
            children: (
              <>
                <Space wrap style={{ marginBottom: 16 }}>
                  <Select
                    allowClear
                    showSearch
                    style={{ width: 180 }}
                    placeholder="品类"
                    optionFilterProp="label"
                    value={categoryFilter}
                    options={categoryOptions}
                    onChange={setCategoryFilter}
                  />
                  <Select
                    allowClear
                    style={{ width: 140 }}
                    placeholder="平台"
                    value={platformFilter}
                    options={platformOptions}
                    onChange={setPlatformFilter}
                  />
                  <Select
                    allowClear
                    style={{ width: 140 }}
                    placeholder="月份"
                    value={monthFilter}
                    options={monthOptions}
                    onChange={setMonthFilter}
                  />
                </Space>
                <Table
                  dataSource={filteredCategories}
                  columns={categoryColumns}
                  rowKey={row => `${row.month ?? ''}-${row.category_code ?? ''}-${row.platform ?? ''}`}
                  size="small"
                  scroll={{ x: 1000 }}
                  pagination={{ pageSize: 20 }}
                />
              </>
            ),
          },
          {
            key: 'trend-source',
            label: '按月趋势与匹配来源',
            children: (
              <Row gutter={16}>
                <Col span={14}>
                  <Card title="按月趋势" size="small">
                    <Table dataSource={data.monthly} columns={monthlyColumns} rowKey="month" size="small" pagination={false} scroll={{ x: 740 }} />
                  </Card>
                </Col>
                <Col span={10}>
                  <Card title="匹配来源分布" size="small">
                    <Table
                      dataSource={data.sources}
                      columns={sourceColumns}
                      rowKey={row => `${row.source}-${row.status}`}
                      size="small"
                      pagination={{ pageSize: 10 }}
                    />
                  </Card>
                </Col>
              </Row>
            ),
          },
          {
            key: 'assets',
            label: '沉淀资产',
            children: (
              <Card size="small">
                <Row gutter={16}>
                  <Col span={4}><Statistic title="URL 映射" value={assets.url_mappings} /></Col>
                  <Col span={4}><Statistic title="已关联型号的映射" value={assets.url_mappings_with_model} /></Col>
                  <Col span={4}><Statistic title="历史对照" value={assets.historical_mappings ?? '统计中…'} /></Col>
                  <Col span={4}><Statistic title="型号 / 品牌" value={`${assets.models.toLocaleString()} / ${assets.brands.toLocaleString()}`} /></Col>
                  <Col span={4}><Statistic title="排除库" value={assets.exclusions} /></Col>
                  <Col span={4}><Statistic title="用户（启用 / 近30天登录）" value={`${assets.active_users} / ${assets.login_users_30d}`} /></Col>
                </Row>
                <Space wrap style={{ marginTop: 16 }}>
                  {assets.url_mapping_sources.map(item => (
                    <Tag key={item.source}>
                      {mappingSourceLabelMap[item.source] ?? item.source}：{item.count.toLocaleString()}（有型号 {item.with_model.toLocaleString()}）
                    </Tag>
                  ))}
                </Space>
              </Card>
            ),
          },
        ]}
      />
    </Space>
  )
}
