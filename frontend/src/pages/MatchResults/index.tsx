import { useState, useMemo, useEffect } from 'react'
import {
  Card, Space, Select, Input, Button, Tabs, Table, Typography, Badge, Row, Col, message,
  Modal, Alert, InputNumber, Upload,
} from 'antd'
import {
  ReloadOutlined, ControlOutlined, DownloadOutlined, UploadOutlined, InboxOutlined,
} from '@ant-design/icons'
import { useRequest } from 'ahooks'
import {
  listCleanJobs, updateMatchCoefficient, updateMatchPrice, listModelExtraFields, listCategories, listMatchSeries,
  bulkUpdateReviewedCoefficient, exportReviewedMatches, previewBulkUpdateReviewedByUrl, confirmBulkUpdateReviewedByUrl, getReviewedBulkUpdateTemplate,
  type CleanJobItem, type ReviewedMatchResultOut,
  type MatchResultsTab, type BulkCoefficientPayload, type BulkUrlUpdateResponse, type BulkUrlUpdatePreviewResponse } from '../../services/api'
import { buildMatchResultsColumns } from './columns'
import { useMatchResultsQuery } from './useMatchResultsQuery'
import ReselectModal from '../Match/components/ReselectModal'

const { Title, Text } = Typography
const { Dragger } = Upload

const MATCH_SOURCE_OPTIONS = [
  { value: 's0',         label: 'URL映射命中' },
  { value: 's0.2',       label: '历史库(旧)' },
  { value: 'historical', label: '历史库命中' },
  { value: 's0.5',       label: '规则命中' },
  { value: 's1',         label: '品牌字段匹配' },
  { value: 's2',         label: '标题品牌码匹配' },
  { value: 's3',         label: '标题品牌名匹配' },
  { value: 's4',         label: '型号码兜底' },
  { value: 'manual',     label: '人工确认' },
  { value: 'llm', label: '模型确认' },
]

const PLATFORM_LABELS: Record<string, string> = {
  jd: '京东', tmall: '天猫', taobao: '淘宝', douyin: '抖音', kuaishou: '快手',
  amazon: '亚马逊', shopee: '虾皮', tiktok: 'TK（TikTok）',
  JD: '京东', TMALL: '天猫', TAOBAO: '淘宝', DOUYIN: '抖音',
  AMAZON: '亚马逊', SHOPEE: '虾皮',
}

const PRICE_FLAG_OPTIONS = [
  { value: 'below',  label: '偏低' },
  { value: 'above',  label: '偏高' },
  { value: 'normal', label: '正常' },
  { value: 'none',   label: '无预警' },
]

const formatSummaryMoney = (value?: number | null) =>
  value == null ? '-' : value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })

const formatSummaryQuantity = (value?: number | null) =>
  value == null ? '-' : value.toLocaleString(undefined, { maximumFractionDigits: 0 })

const formatMonth = (value: number) => `${Math.floor(value / 100)}-${String(value % 100).padStart(2, '0')}`

export default function MatchResultsPage() {
  const { state, setState, reset, data, loading, refresh, canQuery } = useMatchResultsQuery()
  const [reselectOpen, setReselectOpen] = useState(false)
  const [reselectMatchId, setReselectMatchId] = useState<number | null>(null)
  const [keywordInput, setKeywordInput] = useState<string>(state.keyword ?? '')
  const [idInput, setIdInput] = useState<string>(state.idKeyword ?? '')
  const [brandInput, setBrandInput] = useState<string>(state.brandKeyword ?? '')
  const [modelInput, setModelInput] = useState<string>(state.modelKeyword ?? '')
  const [coefficientDrafts, setCoefficientDrafts] = useState<Record<number, number | null>>({})
  const [editedCoefficientIds, setEditedCoefficientIds] = useState<Set<number>>(new Set())
  const [savingCoefficientIds, setSavingCoefficientIds] = useState<Set<number>>(new Set())
  const [priceCoefficientDrafts, setPriceCoefficientDrafts] = useState<Record<number, number | null>>({})
  const [editedPriceIds, setEditedPriceIds] = useState<Set<number>>(new Set())
  const [savingPriceIds, setSavingPriceIds] = useState<Set<number>>(new Set())
  const [bulkOpen, setBulkOpen] = useState(false)
  const [bulkTarget, setBulkTarget] = useState<'price' | 'sales'>('sales')
  const [bulkCoefficient, setBulkCoefficient] = useState<number | null>(null)
  const [bulkSaving, setBulkSaving] = useState(false)
  const [excludedIds, setExcludedIds] = useState<Set<number>>(new Set())
  const [exporting, setExporting] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [uploadPreview, setUploadPreview] = useState<BulkUrlUpdatePreviewResponse | null>(null)
  const [uploadResult, setUploadResult] = useState<BulkUrlUpdateResponse | null>(null)
  const [confirmingUpload, setConfirmingUpload] = useState(false)

  useEffect(() => {
    setKeywordInput(state.keyword ?? '')
  }, [state.keyword])

  useEffect(() => {
    setIdInput(state.idKeyword ?? '')
  }, [state.idKeyword])

  useEffect(() => {
    setExcludedIds(new Set())
  }, [
    state.cleanJobId, state.tab, state.month, state.matchSource.join(','), state.priceFlag,
    state.keyword, state.idKeyword, state.platform, state.brandKeyword,
    state.modelKeyword, state.categoryCode, state.series, state.coefficientFilter,
  ])

  useEffect(() => {
    setBrandInput(state.brandKeyword ?? '')
  }, [state.brandKeyword])

  useEffect(() => {
    setModelInput(state.modelKeyword ?? '')
  }, [state.modelKeyword])

  useEffect(() => {
    setCoefficientDrafts(prev => {
      const next = { ...prev }
      for (const item of data?.items ?? []) {
        if (!(item.id in next)) next[item.id] = item.sales_coefficient ?? null
      }
      return next
    })
    setPriceCoefficientDrafts(prev => {
      const next = { ...prev }
      for (const item of data?.items ?? []) {
        if (!(item.id in next)) {
          next[item.id] = item.price != null && item.price !== 0 && item.adjusted_price != null
            ? Number((item.adjusted_price / item.price).toFixed(4))
            : null
        }
      }
      return next
    })
  }, [data?.items])

  const handleCoefficientChange = (matchId: number, value: number | null) => {
    setCoefficientDrafts(prev => ({ ...prev, [matchId]: value }))
    setEditedCoefficientIds(prev => new Set(prev).add(matchId))
  }

  const handleSaveCoefficient = async (matchId: number) => {
    const coefficient = coefficientDrafts[matchId] ?? null
    setSavingCoefficientIds(prev => new Set(prev).add(matchId))
    try {
      const res = await updateMatchCoefficient(matchId, coefficient)
      setCoefficientDrafts(prev => ({ ...prev, [matchId]: res.data.sales_coefficient ?? null }))
      setEditedCoefficientIds(prev => { const next = new Set(prev); next.delete(matchId); return next })
      message.success(coefficient == null ? '已清除调整系数' : '已保存调整系数')
      refresh()
    } catch (error) {
      console.error(error)
      message.error('保存调整系数失败')
    } finally {
      setSavingCoefficientIds(prev => { const next = new Set(prev); next.delete(matchId); return next })
    }
  }

  const handlePriceCoefficientChange = (matchId: number, value: number | null) => {
    setPriceCoefficientDrafts(prev => ({ ...prev, [matchId]: value }))
    setEditedPriceIds(prev => new Set(prev).add(matchId))
  }

  const handleSavePrice = async (matchId: number) => {
    const price = data?.items?.find(item => item.id === matchId)?.price ?? null
    const coefficient = priceCoefficientDrafts[matchId] ?? null
    const adjustedPrice = price != null && coefficient != null ? Number((price * coefficient).toFixed(2)) : null
    setSavingPriceIds(prev => new Set(prev).add(matchId))
    try {
      const res = await updateMatchPrice(matchId, adjustedPrice)
      setPriceCoefficientDrafts(prev => {
        const next = { ...prev }
        const currentPrice = res.data.price ?? price
        next[matchId] = currentPrice != null && currentPrice !== 0 && res.data.adjusted_price != null
          ? Number((res.data.adjusted_price / currentPrice).toFixed(4))
          : null
        return next
      })
      setEditedPriceIds(prev => { const next = new Set(prev); next.delete(matchId); return next })
      message.success(adjustedPrice == null ? '已清除调整后价格' : '已保存调整后价格')
      refresh()
    } catch (error) {
      console.error(error)
      message.error('保存调整后价格失败')
    } finally {
      setSavingPriceIds(prev => { const next = new Set(prev); next.delete(matchId); return next })
    }
  }

  const { data: jobsData } = useRequest(
    () => listCleanJobs(state.categoryCode ? { category_code: state.categoryCode } : undefined).then(r => r.data),
    { refreshDeps: [state.categoryCode] },
  )
  const jobOptions = useMemo(
    () => (jobsData ?? [])
      .filter((j: CleanJobItem) => state.month == null || j.month === state.month)
      .map((j: CleanJobItem) => ({
        value: j.id,
        label: `#${j.id} · ${j.task_name || '未命名任务'}`,
      })),
    [jobsData, state.month],
  )
  const monthOptions = useMemo(
    () => Array.from(new Set(
      (jobsData ?? [])
        .map((j: CleanJobItem) => j.month)
        .filter((m): m is number => m != null)
    ))
      .sort((a, b) => b - a)
      .map(m => ({ value: m, label: `${Math.floor(m / 100)}-${String(m % 100).padStart(2, '0')}` })),
    [jobsData],
  )
  const platformOptions = useMemo(() => Array.from(new Set(
    (jobsData ?? []).map((job: CleanJobItem) => job.platform).filter(Boolean) as string[]
  )).sort((a, b) => a.localeCompare(b)).map(platform => ({ value: platform, label: PLATFORM_LABELS[platform] ?? PLATFORM_LABELS[platform.toLowerCase()] ?? platform })), [jobsData])

  const { data: categoriesData } = useRequest(() => listCategories().then(r => r.data))
  const categoryOptions = useMemo(
    () => (categoriesData ?? []).map((c: { code: string; name: string }) => ({ value: c.code, label: `${c.name}（${c.code}）` })),
    [categoriesData],
  )
  const { data: extraFieldsData } = useRequest(() => listModelExtraFields().then(r => r.data))
  const seriesCategories = useMemo(() => new Set(
    (extraFieldsData ?? []).filter(f => f.field_key === 'series').map(f => f.category_code)
  ), [extraFieldsData])
  // 有效品类：优先用筛选的品类，否则用所选任务的品类（任务未选时取全局）
  const effectiveCategoryCode = useMemo(() => {
    if (state.categoryCode) return state.categoryCode
    if (state.cleanJobId != null) {
      const job = (jobsData ?? []).find(j => j.id === state.cleanJobId)
      return job?.category_code || job?.dispatch_category_code || undefined
    }
    return undefined
  }, [state.categoryCode, state.cleanJobId, jobsData])
  const showSeriesFilter = effectiveCategoryCode != null && seriesCategories.has(effectiveCategoryCode)
  const [seriesOptions, setSeriesOptions] = useState<string[]>([])
  useEffect(() => {
    if (!showSeriesFilter) {
      setSeriesOptions([])
      return
    }
    listMatchSeries({ category_code: effectiveCategoryCode })
      .then(r => setSeriesOptions(r.data ?? []))
      .catch(() => setSeriesOptions([]))
  }, [showSeriesFilter, effectiveCategoryCode])

  const columns = useMemo(
    () => buildMatchResultsColumns({
      coefficientDrafts,
      editedCoefficientIds,
      savingCoefficientIds,
      priceCoefficientDrafts,
      editedPriceIds,
      savingPriceIds,
      onCoefficientChange: handleCoefficientChange,
      onSaveCoefficient: handleSaveCoefficient,
      onPriceCoefficientChange: handlePriceCoefficientChange,
      onSavePrice: handleSavePrice,
      showSeriesColumn: showSeriesFilter,
      onReselect: (row: ReviewedMatchResultOut) => {
        setReselectMatchId(row.id)
        setReselectOpen(true)
      },
    }),
    [
      coefficientDrafts, editedCoefficientIds, savingCoefficientIds,
      priceCoefficientDrafts, editedPriceIds, savingPriceIds,
      showSeriesFilter,
    ],
  )

  const buildFilterPayload = (): Omit<BulkCoefficientPayload, 'target' | 'coefficient'> => ({
    tab: state.tab,
    clean_job_id: state.cleanJobId,
    month: state.month,
    match_source: state.matchSource.length > 0 ? state.matchSource : undefined,
    price_flag: state.priceFlag,
    keyword: state.keyword || undefined,
    id_keyword: state.idKeyword || undefined,
    platform: state.platform,
    brand_keyword: state.brandKeyword || undefined,
    model_keyword: state.modelKeyword || undefined,
    category_code: state.categoryCode,
    series: state.series,
    coefficient_filter: state.coefficientFilter,
  })

  const handleBulkConfirm = async () => {
    setBulkSaving(true)
    try {
      const res = await bulkUpdateReviewedCoefficient({
        ...buildFilterPayload(),
        target: bulkTarget,
        coefficient: bulkCoefficient,
        exclude_ids: [...excludedIds],
      })
      message.success(`已批量更新 ${res.data.updated_count} 条`)
      if (res.data.skipped_range_count) message.info(`已跳过 ${res.data.skipped_range_count} 条区间价格，未参与单价计算`)
      setBulkOpen(false)
      refresh()
    } finally {
      setBulkSaving(false)
    }
  }

  const downloadBlob = (blob: Blob, filename: string) => {
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    setTimeout(() => window.URL.revokeObjectURL(url), 100)
  }

  const handleExport = async () => {
    if (!canQuery) {
      message.warning('请先选择品类或清洗任务')
      return
    }
    setExporting(true)
    try {
      const res = await exportReviewedMatches(buildFilterPayload())
      downloadBlob(
        new Blob([res.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
        '匹配结果_清洗数据.xlsx',
      )
      message.success('导出成功')
    } catch (err: any) {
      let detail = err?.response?.data?.detail
      if (err?.response?.data instanceof Blob) {
        try { detail = JSON.parse(await err.response.data.text()).detail } catch { /* use fallback */ }
      }
      message.error(detail || '导出失败，请缩小筛选范围后重试')
    } finally {
      setExporting(false)
    }
  }

  const handleDownloadUploadTemplate = async () => {
    try {
      const res = await getReviewedBulkUpdateTemplate()
      downloadBlob(
        new Blob([res.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }),
        '批量改销量价格模板.xlsx',
      )
    } catch {
      message.error('模板下载失败')
    }
  }

  const handleUploadFile = async (file: File) => {
    setUploading(true)
    setUploadPreview(null)
    setUploadResult(null)
    try {
      const formData = new FormData()
      formData.append('file', file)
      const res = await previewBulkUpdateReviewedByUrl(formData, state.cleanJobId, state.month)
      setUploadPreview(res.data)
      if (!res.data.preview_id) {
        message.warning('没有可导入的数据，请查看错误信息')
      }
    } catch {
      message.error('上传失败，请检查文件格式后重试')
    } finally {
      setUploading(false)
    }
    return false
  }

  const handleConfirmUpload = async () => {
    if (!uploadPreview?.preview_id) return
    setConfirmingUpload(true)
    try {
      const res = await confirmBulkUpdateReviewedByUrl(uploadPreview.preview_id)
      setUploadResult(res.data)
      setUploadPreview(null)
      if (res.data.updated_count > 0) {
        message.success(`已更新 ${res.data.updated_count} 条匹配结果`)
        setCoefficientDrafts({})
        setPriceCoefficientDrafts({})
        setEditedCoefficientIds(new Set())
        setEditedPriceIds(new Set())
        refresh()
      } else {
        message.warning('未更新任何匹配结果，请查看失败原因')
      }
    } catch {
      message.error('确认导入失败，请重试')
    } finally {
      setConfirmingUpload(false)
    }
  }

  const counts = data?.counts ?? { all: 0, pending_review: 0, confirmed: 0, ai_confirmed: 0 }
  const items: ReviewedMatchResultOut[] = data?.items ?? []
  const total = data?.total ?? 0
  const selectedCount = Math.max(0, total - excludedIds.size)
  const currentPageSelectedKeys = items.filter(item => !excludedIds.has(item.id)).map(item => item.id)
  const summary = data?.summary
  const uploadSummary = uploadResult ?? uploadPreview
  const isPreview = !uploadResult && !!uploadPreview

  const tabItems = [
    { key: 'all',            label: <span>全部 <Badge count={counts.all} showZero style={{ backgroundColor: '#8c8c8c' }} /></span> },
    { key: 'pending_review', label: <span>待复核·自动匹配 <Badge count={counts.pending_review} showZero style={{ backgroundColor: '#fa8c16' }} /></span> },
    { key: 'confirmed',      label: <span>已人工确认 <Badge count={counts.confirmed} showZero style={{ backgroundColor: '#1677ff' }} /></span> },
    { key: 'ai_confirmed', label: <span>模型确认 <Badge count={counts.ai_confirmed ?? 0} showZero style={{ backgroundColor: '#08979c' }} /></span> },
  ]

  return (
    <Space direction="vertical" size="middle" style={{ width: '100%' }}>
      <Title level={3} style={{ margin: 0 }}>匹配结果</Title>
      <Card>
        <Row gutter={[12, 12]} align="middle">
          <Col>
            <Space>
              <Text type="secondary">任务：</Text>
              <Select
                allowClear showSearch style={{ width: 260 }}
                placeholder="按任务筛选（可选）"
                value={state.cleanJobId}
                options={jobOptions}
                optionFilterProp="label"
                onChange={v => setState({ cleanJobId: v ?? undefined, series: undefined })}
              />
            </Space>
          </Col>
          <Col>
            <Space>
              <Text type="secondary">月份：</Text>
              <Select
                allowClear showSearch style={{ width: 150 }}
                placeholder="全部月份"
                value={state.month}
                options={monthOptions}
                optionFilterProp="label"
                onChange={month => setState({ month: month ?? undefined, cleanJobId: undefined })}
              />
            </Space>
          </Col>
          <Col>
            <Space>
              <Text type="secondary">来源：</Text>
              <Select
                mode="multiple" allowClear style={{ width: 320 }}
                placeholder="匹配来源（多选）"
                value={state.matchSource}
                options={MATCH_SOURCE_OPTIONS}
                onChange={v => setState({ matchSource: v })}
              />
            </Space>
          </Col>
          <Col>
            <Space>
              <Text type="secondary">价格预警：</Text>
              <Select
                allowClear style={{ width: 140 }}
                placeholder="预警"
                value={state.priceFlag}
                options={PRICE_FLAG_OPTIONS}
                onChange={v => setState({ priceFlag: v ?? undefined })}
              />
            </Space>
          </Col>
          <Col>
            <Select
              allowClear
              showSearch
              style={{ width: 160 }}
              placeholder="平台"
              value={state.platform}
              options={platformOptions}
              optionFilterProp="label"
              onChange={platform => setState({ platform })}
            />
          </Col>
          <Col>
            <Select
              allowClear
              showSearch
              style={{ width: 180 }}
              placeholder="品类"
              value={state.categoryCode}
              options={categoryOptions}
              optionFilterProp="label"
              onChange={categoryCode => setState({ categoryCode, cleanJobId: undefined, series: undefined })}
            />
          </Col>
          {showSeriesFilter && (
            <Col>
              <Select
                allowClear
                showSearch
                style={{ width: 160 }}
                placeholder="产品系列"
                value={state.series}
                options={seriesOptions.map(s => ({ value: s, label: s }))}
                optionFilterProp="label"
                onChange={series => setState({ series })}
              />
            </Col>
          )}
          <Col>
            <Input.Search
              allowClear
              style={{ width: 180 }}
              placeholder="品牌"
              value={brandInput}
              onChange={e => setBrandInput(e.target.value)}
              onSearch={value => setState({ brandKeyword: value.trim() })}
            />
          </Col>
          <Col>
            <Input.Search
              allowClear
              style={{ width: 180 }}
              placeholder="匹配型号"
              value={modelInput}
              onChange={e => setModelInput(e.target.value)}
              onSearch={value => setState({ modelKeyword: value.trim() })}
            />
          </Col>
          <Col>
            <Select
              allowClear
              style={{ width: 160 }}
              placeholder="调整系数"
              value={state.coefficientFilter}
              options={[
                { value: 'with', label: '有调整系数' },
                { value: 'without', label: '无调整系数' },
              ]}
              onChange={coefficientFilter => setState({ coefficientFilter })}
            />
          </Col>
          <Col>
            <Input.Search
              allowClear
              placeholder="商品ID / 链接"
              value={idInput}
              onChange={e => setIdInput(e.target.value)}
              onSearch={v => setState({ idKeyword: v.trim() })}
              style={{ width: 220 }}
            />
          </Col>
          <Col flex="auto">
            <Input.Search
              allowClear
              placeholder="按商品名称搜索"
              value={keywordInput}
              onChange={e => setKeywordInput(e.target.value)}
              onSearch={v => setState({ keyword: v })}
              style={{ maxWidth: 320 }}
            />
          </Col>
          <Col>
            <Space>
              <Button onClick={reset}>重置</Button>
              <Button icon={<ReloadOutlined />} onClick={refresh}>刷新</Button>
            </Space>
          </Col>
        </Row>
        {!canQuery && (
          <Alert
            type="info"
            showIcon
            style={{ marginTop: 8 }}
            message="请先选择品类、清洗任务或月份，再查看匹配结果"
          />
        )}
      </Card>

      {canQuery && (
        <>
      <Card size="small" styles={{ body: { padding: 12 } }}>
        <Row gutter={[16, 8]}>
          <Col xs={24} md={8}>
            <Space direction="vertical" size={2}>
              <Text strong>价格</Text>
              <Text type="secondary">原价格 {formatSummaryMoney(summary?.original_price)}</Text>
              <Text type="secondary">调整后价格 {formatSummaryMoney(summary?.adjusted_price)}</Text>
              {data?.items?.some(item => item.price_raw && item.price == null) && (
                <Text type="secondary">区间价不计入价格及价格×销量合计，原始销额仍保留。</Text>
              )}
            </Space>
          </Col>
          <Col xs={24} md={8}>
            <Space direction="vertical" size={2}>
              <Text strong>销量</Text>
              <Text type="secondary">原销量 {formatSummaryQuantity(summary?.original_sales_qty)}</Text>
              <Text type="secondary">调整后销量 {formatSummaryQuantity(summary?.adjusted_sales_qty)}</Text>
            </Space>
          </Col>
          <Col xs={24} md={8}>
            <Space direction="vertical" size={2}>
              <Text strong>消费金额</Text>
              <Text type="secondary">整体消费价格 {formatSummaryMoney(summary?.original_consumption_amount)}</Text>
              <Text type="secondary">调整后消费价格 {formatSummaryMoney(summary?.adjusted_consumption_amount)}</Text>
            </Space>
          </Col>
        </Row>
      </Card>

      <Card>
        <Space style={{ marginBottom: 12 }} wrap>
          <Button
            icon={<DownloadOutlined />}
            loading={exporting}
            onClick={handleExport}
          >
            下载
          </Button>
          <Button
            icon={<UploadOutlined />}
            onClick={() => { setUploadPreview(null); setUploadResult(null); setUploadOpen(true) }}
          >
            批量上传量价
          </Button>
          <Button
            icon={<ControlOutlined />}
            onClick={() => setBulkOpen(true)}
            disabled={selectedCount === 0}
          >
            批量调整系数
          </Button>
          <Text type="secondary">
            已选 {selectedCount} / {total} 条（默认全选当前筛选结果）
          </Text>
          {excludedIds.size > 0 && (
            <Button size="small" onClick={() => setExcludedIds(new Set())}>
              恢复全选
            </Button>
          )}
        </Space>
        <Tabs
          activeKey={state.tab}
          items={tabItems}
          onChange={k => setState({ tab: k as MatchResultsTab })}
        />
        <Table
          rowKey="id"
          size="small"
          loading={loading}
          columns={columns}
          dataSource={items}
          rowSelection={{
            selectedRowKeys: currentPageSelectedKeys,
            preserveSelectedRowKeys: true,
            onSelect: (record, selected) => {
              setExcludedIds(prev => {
                const next = new Set(prev)
                if (selected) next.delete(record.id)
                else next.add(record.id)
                return next
              })
            },
            onSelectAll: (selected, _selectedRows, changeRows) => {
              setExcludedIds(prev => {
                const next = new Set(prev)
                for (const row of changeRows) {
                  if (selected) next.delete(row.id)
                  else next.add(row.id)
                }
                return next
              })
            },
          }}
          scroll={{ x: 1280 }}
          pagination={{
            current: state.page,
            pageSize: 20,
            total,
            onChange: p => setState({ page: p }),
            showTotal: t => `共 ${t} 条`,
          }}
        />
      </Card>
        </>
      )}

      <Modal
        title="批量调整系数"
        open={bulkOpen}
        onOk={handleBulkConfirm}
        onCancel={() => setBulkOpen(false)}
        confirmLoading={bulkSaving}
        okText="确认调整"
        cancelText="取消"
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Alert
            type="info"
            showIcon
            message={`已选 ${selectedCount} / ${total} 条（当前筛选 + 当前 Tab），将对这些结果整体生效。`}
          />
          <Space>
            <Text>调整对象</Text>
            <Select
              style={{ width: 160 }}
              value={bulkTarget}
              onChange={value => setBulkTarget(value as 'price' | 'sales')}
              options={[
                { value: 'sales', label: '销量系数' },
                { value: 'price', label: '价格系数' },
              ]}
            />
          </Space>
          <Space>
            <Text>{bulkTarget === 'sales' ? '销量系数' : '价格系数'}</Text>
            <InputNumber
              min={0}
              max={999.9999}
              step={0.01}
              precision={4}
              placeholder="留空=清除"
              value={bulkCoefficient}
              onChange={value => setBulkCoefficient(value == null ? null : Number(value))}
              style={{ width: 180 }}
            />
          </Space>
          <Text type="secondary">
            价格系数：调整后价格 = 原价格 × 系数；销量系数：调整后销量 = 原销量 × 系数。留空表示清除该系数。
          </Text>
        </Space>
      </Modal>

      <Modal
        title="批量上传改销量/价格"
        open={uploadOpen}
        onCancel={() => { setUploadOpen(false); setUploadPreview(null); setUploadResult(null) }}
        footer={
          uploadPreview?.preview_id ? (
            <Space>
              <Button onClick={() => { setUploadPreview(null); setUploadOpen(false) }}>取消</Button>
              <Button type="primary" loading={confirmingUpload} onClick={handleConfirmUpload}>
                确认导入
              </Button>
            </Space>
          ) : (
            <Button onClick={() => setUploadOpen(false)}>关闭</Button>
          )
        }
        width={1000}
        destroyOnClose
      >
        <Space direction="vertical" size={12} style={{ width: '100%' }}>
          <Alert
            type="info"
            showIcon
            message="按商品链接匹配已有匹配结果，填写新的销量/价格后系统自动换算调整系数。"
            description={
              state.cleanJobId != null
                ? `仅更新当前任务 #${state.cleanJobId} 下的匹配结果。`
                : state.month != null
                  ? `仅更新 ${formatMonth(state.month)} 的匹配结果。`
                  : '未选择任务/月份：将更新全库中该链接对应的可调整匹配结果。'
            }
          />
          <Space>
            <Text type="secondary">文件需包含「商品链接」，以及「销量」「价格」中至少一列。</Text>
            <Button type="link" size="small" onClick={handleDownloadUploadTemplate}>
              下载模板
            </Button>
          </Space>
          <Dragger
            accept=".xlsx,.csv"
            multiple={false}
            showUploadList={false}
            disabled={uploading || confirmingUpload}
            beforeUpload={handleUploadFile}
          >
            <p className="ant-upload-drag-icon">
              <InboxOutlined />
            </p>
            <p className="ant-upload-text">点击或拖拽 Excel / CSV 到此处上传</p>
            <p className="ant-upload-hint">支持 .xlsx / .csv，上传后先预览，确认后再导入</p>
          </Dragger>
          {uploading && <Text type="secondary">正在解析并生成预览，请稍候…</Text>}
          {confirmingUpload && <Text type="secondary">正在导入，请稍候…</Text>}
          {uploadSummary && (
            <Alert
              type={uploadResult ? (uploadSummary.updated_count > 0 ? 'success' : 'warning') : 'info'}
              showIcon
              message={
                uploadResult
                  ? `已导入：处理 ${uploadSummary.rows} 行，更新 ${uploadSummary.updated_count} 条匹配结果，跳过 ${uploadSummary.skipped_rows} 行`
                  : `预览：处理 ${uploadSummary.rows} 行，将更新 ${uploadSummary.updated_count} 条匹配结果，跳过 ${uploadSummary.skipped_rows} 行`
              }
              description={(
                <Space direction="vertical" size={4} style={{ width: '100%' }}>
                  <Text type="secondary">命中链接 {uploadSummary.matched_urls} 个。</Text>
                  {isPreview && (
                    <Text type="warning">
                      以下为预览结果，尚未写入数据库；确认无误后点「确认导入」，有问题可直接取消。
                    </Text>
                  )}
                  {uploadSummary.errors.length > 0 && (
                    <div style={{ maxHeight: 160, overflow: 'auto' }}>
                      {uploadSummary.errors.map((error, index) => (
                        <div key={`${error}-${index}`}><Text type="danger">{error}</Text></div>
                      ))}
                    </div>
                  )}
                </Space>
              )}
            />
          )}
          {uploadSummary && uploadSummary.updated_items.length > 0 && (
            <Space direction="vertical" size={6} style={{ width: '100%' }}>
              <Text strong>
                {isPreview ? '预览明细' : '更新明细'}（共 {uploadSummary.updated_items_total} 条
                {uploadSummary.updated_items_truncated ? '，仅展示前 500 条' : ''}）
              </Text>
              <Table
                rowKey="match_result_id"
                size="small"
                dataSource={uploadSummary.updated_items}
                pagination={{ pageSize: 5, showSizeChanger: false, showTotal: t => `共 ${t} 条` }}
                scroll={{ x: 900, y: 260 }}
                columns={[
                  {
                    title: '商品ID', dataIndex: 'item_id', width: 140,
                    render: (value: string | null) => value ? <Text copyable style={{ fontSize: 12 }}>{value}</Text> : '-',
                  },
                  {
                    title: '商品名称', dataIndex: 'item_name', width: 200, ellipsis: true,
                    render: (value: string | null) => value ?? '-',
                  },
                  {
                    title: '商品链接', dataIndex: 'item_url', width: 220, ellipsis: true,
                    render: (value: string | null) => value
                      ? <a href={value} target="_blank" rel="noreferrer">{value}</a>
                      : '-',
                  },
                  {
                    title: '原价格', dataIndex: 'price', width: 90,
                    render: (value: number | null) => value != null ? value.toFixed(2) : '-',
                  },
                  {
                    title: '调整后价格', dataIndex: 'adjusted_price', width: 100,
                    render: (value: number | null) => value != null ? value.toFixed(2) : '-',
                  },
                  {
                    title: '销量系数', dataIndex: 'sales_coefficient', width: 100,
                    render: (value: number | null) => value != null ? String(Number(value.toFixed(4))) : '-',
                  },
                  {
                    title: '调整后销量', dataIndex: 'adjusted_sales_qty', width: 100,
                    render: (value: number | null) => value != null ? value.toLocaleString() : '-',
                  },
                ]}
              />
            </Space>
          )}
        </Space>
      </Modal>

      <ReselectModal
        open={reselectOpen}
        matchId={reselectMatchId}
        onClose={() => { setReselectOpen(false); setReselectMatchId(null) }}
        onSuccess={() => refresh()}
      />
    </Space>
  )
}
