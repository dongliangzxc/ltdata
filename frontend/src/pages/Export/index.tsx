import { formatWeek } from '../../utils/dataPeriod'
import DataPeriodFilter from '../../components/DataPeriodFilter'
import { useMemo, useState, useEffect, useRef } from 'react'
import {
  Card, Select, Input, Button, Table, Space, Typography, message,
  Row, Col, Alert, Tag, Tooltip
} from 'antd'
import { ExportOutlined, DownloadOutlined, ReloadOutlined, LoadingOutlined } from '@ant-design/icons'
import { useRequest } from 'ahooks'
import {
  triggerExport,
  downloadExport,
  listExportJobs,
  getExportFilters,
  type ExportFilterOption,
  type ExportJobItem,
  type UserProfile,
} from '../../services/api'

const { Text } = Typography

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

const platformLabelMap: Record<string, string> = {
  jd: '京东',
  tmall: '天猫',
  taobao: '淘宝',
  douyin: '抖音', kuaishou: '快手',
  amazon: '亚马逊',
  shopee: '虾皮', tiktok: 'TK（TikTok）',
}

const emptyFilterOptions: ExportFilterOption = {
  months: [],
  platforms: [],
  categories: [],
}

const formatPlatform = (value?: string | null) => value ? (platformLabelMap[value.toLowerCase()] ?? value) : '-'

export default function ExportPage() {
  const [periodType, setPeriodType] = useState<'month' | 'week'>('month')
  const [week, setWeek] = useState<number | undefined>()
  const [selectedMonths, setSelectedMonths] = useState<number[]>([])
  const [selectedCategoryCode, setSelectedCategoryCode] = useState<string | undefined>(undefined)
  const [selectedPlatforms, setSelectedPlatforms] = useState<string[]>([])
  const [filenamePrefix, setFilenamePrefix] = useState('已处理数据')
  const [triggering, setTriggering] = useState(false)
  const [exportJobs, setExportJobs] = useState<ExportJobItem[]>([])
  const [downloading, setDownloading] = useState<Set<number>>(new Set())
  const requestId = useRef(0)
  const loadingHistory = useRef(false)
  const pollTimerRef = useRef<ReturnType<typeof setInterval> | null>(null)

  const { data: filterData, loading: filterLoading } = useRequest<ExportFilterOption, []>(
    () => getExportFilters().then(r => r.data)
  )
  const filterOptions = filterData ?? emptyFilterOptions
  const currentUser = readStoredUser()
  const visibleCategories = useMemo(() => {
    if (!currentUser) return filterOptions.categories
    if (currentUser.is_admin === 1) return filterOptions.categories
    if (!currentUser.category_permissions?.length) return filterOptions.categories
    const allowed = new Set(currentUser.category_permissions)
    return filterOptions.categories.filter(category => allowed.has(category.code))
  }, [filterOptions.categories, currentUser])
  const categoryOptions = useMemo(
    () => visibleCategories.map(category => ({ value: category.code, label: category.name })),
    [visibleCategories]
  )

  const categoryLabelMap = useMemo(
    () => visibleCategories.reduce<Record<string, string>>((acc, category) => {
      acc[category.code] = category.name
      return acc
    }, {}),
    [visibleCategories]
  )

  const platformOptions = useMemo(
    () => filterOptions.platforms.map(platform => ({ value: platform, label: formatPlatform(platform) })),
    [filterOptions.platforms]
  )

  const loadExportJobs = () => {
    const id = ++requestId.current
    loadingHistory.current = true
    listExportJobs().then(r => {
      if (requestId.current === id) setExportJobs(r.data.data ?? [])
    }).catch(() => {}).finally(() => {
      if (requestId.current === id) loadingHistory.current = false
    })
  }

  useEffect(() => {
    loadExportJobs()
    return () => { requestId.current++ }
  }, [])

  useEffect(() => {
    const hasPending = exportJobs.some(j => j.status === 'pending' || j.status === 'running')
    if (hasPending) {
      if (!pollTimerRef.current) {
        pollTimerRef.current = setInterval(() => {
          if (!loadingHistory.current) loadExportJobs()
        }, 2000)
      }
    } else if (pollTimerRef.current) {
      clearInterval(pollTimerRef.current)
      pollTimerRef.current = null
    }
    return () => {
      if (pollTimerRef.current) {
        clearInterval(pollTimerRef.current)
        pollTimerRef.current = null
      }
    }
  }, [exportJobs])

  const handleTrigger = async () => {
    if (selectedMonths.length === 0) { message.warning('请选择月度'); return }
    if (!selectedCategoryCode) { message.warning('请选择品类'); return }
    if (selectedPlatforms.length === 0) { message.warning('请选择平台'); return }
    setTriggering(true)
    try {
      await triggerExport({
        months: selectedMonths,
        period_type: periodType,
        weeks: week ? [week] : [],
        category_code: selectedCategoryCode,
        platforms: selectedPlatforms,
        filename_prefix: filenamePrefix,
      })
      message.success('导出任务已提交，文件生成后可在下方下载')
      loadExportJobs()
    } catch {
      // The API interceptor displays the task completion/permission reason.
    } finally {
      setTriggering(false)
    }
  }

  const statusTag = (status: ExportJobItem['status']) => {
    const map: Record<string, { color: string; label: string }> = {
      pending: { color: 'default', label: '排队中' },
      running: { color: 'processing', label: '生成中' },
      done: { color: 'success', label: '已完成' },
      error: { color: 'error', label: '失败' },
    }
    const { color, label } = map[status] ?? { color: 'default', label: status }
    return <Tag color={color}>{status === 'running' ? <><LoadingOutlined /> {label}</> : label}</Tag>
  }

  const handleDownload = async (row: ExportJobItem) => {
    if (!row.token || downloading.has(row.id)) return
    setDownloading(prev => new Set(prev).add(row.id))
    try {
      await downloadExport(row.token, row.filename)
      loadExportJobs()
    } catch {
      // The API interceptor displays the reason, including rejected legacy files.
    } finally {
      setDownloading(prev => {
        const next = new Set(prev)
        next.delete(row.id)
        return next
      })
    }
  }

  const formatExportScope = (row: ExportJobItem) => {
    if (!row.months?.length && !row.category_code && !row.platforms?.length) return '范围未记录'
    const months = row.months?.join('、') || '月份未记录'
    const category = row.category_name || categoryLabelMap[row.category_code ?? ''] || row.category_code || '品类未记录'
    const platforms = row.platforms?.map(formatPlatform).join('、') || '平台未记录'
    const period = row.period_type === 'week'
      ? `周度 ${row.weeks?.length ? row.weeks.map(formatWeek).join('、') : '全部周次'}`
      : '月度'
    return `${months}｜${period}｜${category}｜${platforms}`
  }

  const exportCols = [
    {
      title: '导出范围', dataIndex: 'clean_job_id',
      render: (_: unknown, row: ExportJobItem) => (
        <div style={{ overflowWrap: 'anywhere' }}>
          <div>{formatExportScope(row)}</div>
          {row.clean_job_id != null && <Text type="secondary" style={{ fontSize: 12 }}>清洗任务 #{row.clean_job_id}</Text>}
        </div>
      ),
    },
    {
      title: '状态', dataIndex: 'status', width: 80,
      render: (v: ExportJobItem['status']) => statusTag(v),
    },
    {
      title: '提交时间', dataIndex: 'created_at', width: 176,
      render: (v: string) => v || '-',
    },
    {
      title: '下载人', dataIndex: 'downloaders', width: 136,
      render: (names?: string[]) => names?.length
        ? <span style={{ overflowWrap: 'anywhere' }}>{names.join('、')}</span>
        : <Text type="secondary">—</Text>,
    },
    {
      title: '操作', width: 96, fixed: 'right' as const,
      render: (_: unknown, row: ExportJobItem) => {
        if (row.status === 'done' && row.token) {
          return (
            <Button
              type="primary"
              size="small"
              icon={<DownloadOutlined />}
              loading={downloading.has(row.id)}
              onClick={() => handleDownload(row)}
            >
              下载
            </Button>
          )
        }
        if (row.status === 'error') {
          return (
            <Tooltip title={row.error_msg}>
              <Text type="danger" style={{ fontSize: 12 }}>查看错误</Text>
            </Tooltip>
          )
        }
        return <Text type="secondary" style={{ fontSize: 12 }}>等待中...</Text>
      },
    },
  ]

  const hasFilterOptions = filterOptions.months.length > 0
    || visibleCategories.length > 0
    || filterOptions.platforms.length > 0

  return (
    <Space direction="vertical" size={16} style={{ width: '100%' }}>
      <Card title="导出配置">
        {!filterLoading && !hasFilterOptions && (
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 16 }}
            message="暂无可导出的清洗结果"
          />
        )}

        <div style={{ marginBottom: 16 }}><DataPeriodFilter value={periodType} week={week} onChange={(value, selectedWeek) => { setPeriodType(value); setWeek(selectedWeek) }} /></div>
        <Row gutter={16} style={{ marginBottom: 16 }}>
          <Col span={8}>
            <Text strong>月度</Text>
            <Select
              mode="multiple"
              style={{ width: '100%', marginTop: 8 }}
              placeholder="选择月度"
              loading={filterLoading}
              value={selectedMonths}
              onChange={setSelectedMonths}
              options={filterOptions.months.map(month => ({ value: month, label: String(month) }))}
            />
          </Col>
          <Col span={8}>
            <Text strong>品类</Text>
            <Select
              showSearch
              allowClear
              style={{ width: '100%', marginTop: 8 }}
              placeholder="选择品类"
              loading={filterLoading}
              value={selectedCategoryCode}
              onChange={setSelectedCategoryCode}
              optionFilterProp="label"
              options={categoryOptions}
            />
          </Col>
          <Col span={8}>
            <Text strong>平台</Text>
            <Select
              mode="multiple"
              style={{ width: '100%', marginTop: 8 }}
              placeholder="选择平台"
              loading={filterLoading}
              value={selectedPlatforms}
              onChange={setSelectedPlatforms}
              options={platformOptions}
            />
          </Col>
        </Row>

        <Space direction="vertical" size={16} style={{ width: '100%' }}>
          <div>
            <Text strong>文件名前缀</Text>
            <Input
              style={{ marginTop: 8 }}
              value={filenamePrefix}
              onChange={e => setFilenamePrefix(e.target.value)}
              placeholder="如：Soundbar 7-8月已处理"
            />
          </div>
          <Button
            type="primary"
            icon={<ExportOutlined />}
            onClick={handleTrigger}
            loading={triggering}
            size="large"
            disabled={selectedMonths.length === 0 || !selectedCategoryCode || selectedPlatforms.length === 0}
          >
            提交导出任务
          </Button>
        </Space>
      </Card>

      <Card
        title="导出历史"
        extra={
          <Button size="small" icon={<ReloadOutlined />} onClick={loadExportJobs}>刷新</Button>
        }
      >
        {exportJobs.length === 0
          ? <Text type="secondary">暂无导出记录</Text>
          : (
            <Table
              dataSource={exportJobs}
              columns={exportCols}
              rowKey="id"
              size="small"
              pagination={false}
              scroll={{ x: 740 }}
            />
          )
        }
      </Card>
    </Space>
  )
}
