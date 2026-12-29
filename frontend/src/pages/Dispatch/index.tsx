import LinkCheckTab from './LinkCheckTab'
import { coverageMonths, formatCoverageChange } from './coverage.mjs'
import { formatWeek } from '../../utils/dataPeriod'
import YearWeekSelect from '../../components/YearWeekSelect'
import { useEffect, useMemo, useState } from 'react'
import {
  Tabs, Table, Button, Tag, Space, Modal, Form, Select,
  Input, InputNumber, Switch, message, Descriptions, Typography,
  Alert, Drawer, Progress, Popconfirm
} from 'antd'
import {
  PlayCircleOutlined, PlusOutlined, EditOutlined, DeleteOutlined, DownloadOutlined, ReloadOutlined
} from '@ant-design/icons'
import { useRequest } from 'ahooks'
import dayjs from 'dayjs'
import {
  listUploadFiles, listDispatchBatches, runDispatch, runDispatchBatch,
  getDispatchBatchStats, listDispatchUnmatched, listDispatchRules,
  createDispatchRule, updateDispatchRule, deleteDispatchRule,
  createDispatchExportJob, listDispatchExportJobs, deleteDispatchExportJob, downloadDispatchExport,
  createDispatchRedispatchJob, listDispatchRedispatchJobs, getDispatchRedispatchJob,
  getDispatchRuleCoverage, getRawFilters,
  type DispatchBatchStatsResponse, type DispatchCategoryStat, type DispatchRuleStat,
  type DispatchExportJob, type DispatchUnmatchedRow, type DispatchRuleCoverageRow, type DispatchMonthlySummary,
  type DispatchRedispatchJob, type DispatchRedispatchItem
} from '../../services/api'
import { useCategoryOptions, type CategoryOption } from '../../hooks/useCategoryOptions'
import { useAuth } from '../../auth/AuthContext'
import { getDispatchExportCategories } from '../../auth/permissions'

const { Text } = Typography

// ─── Types ───────────────────────────────────────────────────
interface UploadFile {
  id: number; filename: string; platform: string; month_range: string; row_count: number
  batch_key?: string | null
}
interface DispatchFileRow extends UploadFile {
  is_batch?: boolean
  file_count?: number
}
interface DispatchBatch {
  id: number; file_id: number; batch_key?: string | null; status: string
  total_rows: number | null; dispatched_rows: number | null; unmatched_rows: number | null
  created_at: string; finished_at: string | null
}
interface DispatchRule {
  id: number; category_code: string; platform: string | null
  field: string; match_type: string; value: string
  item_name_keyword: string | null; priority: number; is_active: number
}

const FIELD_OPTIONS = [
  { value: 'category_lv0', label: 'Lv0类目' },
  { value: 'category_lv1', label: 'Lv1类目' },
  { value: 'category_lv2', label: 'Lv2类目' },
  { value: 'category_lv3', label: 'Lv3类目' },
  { value: 'source_category_name', label: '文件名品类名称' },
  { value: 'item_name', label: '商品名称' },
]
const MATCH_TYPE_OPTIONS = [
  { value: 'contains', label: '包含' },
  { value: 'equals', label: '精准' },
]
const PLATFORM_OPTIONS = [
  { value: 'jd', label: '京东' },
  { value: 'tmall', label: '天猫' },
  { value: 'taobao', label: '淘宝' },
  { value: 'kuaishou', label: '快手' },
  { value: 'douyin', label: '抖音' },
  { value: 'amazon', label: '亚马逊' },
  { value: 'shopee', label: '虾皮' },
  { value: 'tiktok', label: 'TK（TikTok）' },
]

const formatRuleDescription = (rule: Pick<DispatchRuleStat, 'field' | 'match_type' | 'value'>) => {
  if (!rule.field || !rule.match_type || !rule.value) return '规则已删除或不可用'
  const fieldLabel = FIELD_OPTIONS.find(o => o.value === rule.field)?.label ?? rule.field
  const matchTypeLabel = MATCH_TYPE_OPTIONS.find(o => o.value === rule.match_type)?.label ?? rule.match_type
  return `${fieldLabel} ${matchTypeLabel} ${rule.value}`
}

const formatPlatform = (platform: string | null) => (
  platform ? (PLATFORM_OPTIONS.find(o => o.value === (platform.toLowerCase() === 'kuaishou' ? 'kuaishou' : platform))?.label ?? platform) : '不限'
)

const formatMonth = (value: number) => `${String(value).slice(0, 4)}-${String(value).slice(4)}`

const formatMonths = (values?: number[] | null, fallback?: number | null) => {
  const months = values && values.length > 0 ? values : fallback ? [fallback] : []
  return months.map(formatMonth).join(', ')
}

const formatDataPlatform = (platform: string | null) => (
  platform ? (PLATFORM_OPTIONS.find(o => o.value === (platform.toLowerCase() === 'kuaishou' ? 'kuaishou' : platform))?.label ?? platform) : '未知平台'
)

const splitItemNameKeywords = (keyword: string | null) => (
  keyword?.split(/[,，、\n\r]+/).map(part => part.trim()).filter(Boolean) ?? []
)

const formatItemNameKeyword = (keyword: string | null) => {
  const keywords = splitItemNameKeywords(keyword)
  return keywords.length ? `商品名包含任一：${keywords.join(' / ')}` : '不限'
}

const normalizeRuleValues = (vals: Record<string, unknown>) => ({
  ...vals,
  platform: vals.platform || null,
  item_name_keyword: vals.item_name_keyword || null,
  is_active: vals.is_active ? 1 : 0,
})

const RuleFormItems = ({ categoryOptions }: { categoryOptions: CategoryOption[] }) => (
  <>
    <Form.Item name="category_code" label="目标品类" rules={[{ required: true }]}>
      <Select options={categoryOptions} placeholder="选择品类" />
    </Form.Item>
    <Form.Item name="platform" label="平台限定">
      <Select options={PLATFORM_OPTIONS} allowClear placeholder="不限" />
    </Form.Item>
    <Form.Item name="field" label="匹配字段" rules={[{ required: true }]}>
      <Select options={FIELD_OPTIONS} />
    </Form.Item>
    <Form.Item name="match_type" label="匹配方式" rules={[{ required: true }]}>
      <Select options={MATCH_TYPE_OPTIONS} />
    </Form.Item>
    <Form.Item name="value" label="匹配值" rules={[{ required: true }]}>
      <Input />
    </Form.Item>
    <Form.Item name="item_name_keyword" label="AND条件—商品名包含任一">
      <Input.TextArea
        autoSize={{ minRows: 1, maxRows: 3 }}
        placeholder="留空=不限；多个词用逗号、顿号或换行分隔"
      />
    </Form.Item>
    <Form.Item name="priority" label="优先级（数字越小越先）" rules={[{ required: true }]}>
      <InputNumber min={1} style={{ width: '100%' }} />
    </Form.Item>
    <Form.Item name="is_active" label="启用" valuePropName="checked">
      <Switch />
    </Form.Item>
  </>
)

function useVisibleCategories() {
  const { user } = useAuth()
  const { options: categoryOptions, loading } = useCategoryOptions()
  const categoryPermissions = user?.category_permissions ?? []
  const visibleCategories = useMemo(
    () => user?.is_admin === 1 || categoryPermissions.length === 0
      ? categoryOptions
      : categoryOptions.filter(category => categoryPermissions.includes(category.value)),
    [categoryOptions, categoryPermissions, user?.is_admin],
  )

  return { visibleCategories, loading }
}

const groupDispatchFiles = (files: UploadFile[]): DispatchFileRow[] => {
  const groups = new Map<string, UploadFile[]>()
  const order: string[] = []
  for (const file of files) {
    const key = file.batch_key ? `batch:${file.batch_key}` : `file:${file.id}`
    if (!groups.has(key)) {
      groups.set(key, [])
      order.push(key)
    }
    groups.get(key)!.push(file)
  }
  return order.map(key => {
    const group = groups.get(key)!
    if (!key.startsWith('batch:')) {
      return { ...group[0], is_batch: false }
    }
    const first = group[0]
    const platforms = Array.from(new Set(group.map(file => file.platform).filter(Boolean)))
    const months = Array.from(new Set(group.map(file => file.month_range).filter(Boolean)))
    return {
      ...first,
      filename: `批量上传（${group.length} 个文件）`,
      platform: platforms.join(' / '),
      month_range: months.join(' / '),
      row_count: group.reduce((sum, file) => sum + (file.row_count || 0), 0),
      is_batch: true,
      file_count: group.length,
    }
  })
}

// ─── Tab 1: 分发管理 ──────────────────────────────────────────
function DispatchManagementTab({ onRulesChanged, visibleCategories, refreshVersion }: { onRulesChanged: () => void; visibleCategories: CategoryOption[]; refreshVersion: number }) {
  const { user } = useAuth()
  const hasCategoryRestriction = user?.is_admin !== 1 && (user?.category_permissions?.length ?? 0) > 0
  const [runningKeys, setRunningKeys] = useState<Set<string>>(new Set())
  const [statsVisible, setStatsVisible] = useState(false)
  const [statsData, setStatsData] = useState<DispatchBatchStatsResponse | null>(null)
  const [currentStatsBatch, setCurrentStatsBatch] = useState<DispatchBatch | null>(null)
  const [unmatchedVisible, setUnmatchedVisible] = useState(false)
  const [unmatchedPage, setUnmatchedPage] = useState(1)
  const [unmatchedPageSize, setUnmatchedPageSize] = useState(20)
  const [unmatchedSearchInput, setUnmatchedSearchInput] = useState('')
  const [unmatchedKeyword, setUnmatchedKeyword] = useState('')
  const [editDrawerOpen, setEditDrawerOpen] = useState(false)
  const [editingRuleId, setEditingRuleId] = useState<number | null>(null)
  const [ruleForm] = Form.useForm()
  const visibleCategoryCodes = useMemo(
    () => new Set(visibleCategories.map(category => category.value)),
    [visibleCategories],
  )

  const { data: files } = useRequest(() => listUploadFiles().then(r => r.data as UploadFile[]))
  const fileRows = useMemo(() => groupDispatchFiles(files ?? []), [files])
  const { data: batches, refresh: refreshBatches } = useRequest(
    () => listDispatchBatches().then(r => r.data as DispatchBatch[]),
    { refreshDeps: [refreshVersion] }
  )
  const {
    data: unmatchedData,
    loading: unmatchedLoading,
  } = useRequest(
    () => currentStatsBatch
      ? listDispatchUnmatched(currentStatsBatch.id, {
        page: unmatchedPage,
        page_size: unmatchedPageSize,
        ...(unmatchedKeyword ? { keyword: unmatchedKeyword } : {}),
      }).then(r => r.data)
      : Promise.resolve({ total: 0, page: 1, page_size: unmatchedPageSize, items: [] }),
    {
      ready: unmatchedVisible && !!currentStatsBatch,
      refreshDeps: [currentStatsBatch?.id, unmatchedPage, unmatchedPageSize, unmatchedKeyword],
    }
  )
  // 构建 file_id / batch_key → latest done batch 映射
  const batchByFile = (batches ?? []).reduce<Record<number, DispatchBatch>>((acc, b) => {
    if (b.status === 'done' && !b.batch_key) {
      if (!acc[b.file_id] || b.id > acc[b.file_id].id) acc[b.file_id] = b
    }
    return acc
  }, {})
  const batchByKey = (batches ?? []).reduce<Record<string, DispatchBatch>>((acc, b) => {
    if (b.status === 'done' && b.batch_key) {
      if (!acc[b.batch_key] || b.id > acc[b.batch_key].id) acc[b.batch_key] = b
    }
    return acc
  }, {})

  const handleRun = async (row: DispatchFileRow) => {
    const key = row.is_batch && row.batch_key ? `batch:${row.batch_key}` : `file:${row.id}`
    setRunningKeys(prev => new Set(prev).add(key))
    try {
      const response = row.is_batch && row.batch_key
        ? await runDispatchBatch(row.batch_key)
        : await runDispatch(row.id)
      const batch = response.data as DispatchBatch
      if (!batch.dispatched_rows) {
        message.warning('分发执行完成，命中 0 条，请查看未识别明细并核对分发规则')
      } else {
        message.success(`分发完成：${batch.dispatched_rows} 条结果，${batch.unmatched_rows ?? 0} 条未匹配`)
      }
      refreshBatches()
      onRulesChanged()
    } finally {
      setRunningKeys(prev => { const s = new Set(prev); s.delete(key); return s })
    }
  }

  const refreshStats = async (batchId: number) => {
    const res = await getDispatchBatchStats(batchId)
    setStatsData(res.data)
  }

  const handleShowStats = async (batch: DispatchBatch) => {
    await refreshStats(batch.id)
    setCurrentStatsBatch(batch)
    setStatsVisible(true)
  }

  const openUnmatchedModal = () => {
    setUnmatchedPage(1)
    setUnmatchedSearchInput('')
    setUnmatchedKeyword('')
    setUnmatchedVisible(true)
  }

  const formatCategoryPath = (row: DispatchUnmatchedRow) => (
    [row.category_lv1, row.category_lv2, row.category_lv3].filter(Boolean).join(' / ') || '-'
  )

  const visibleStatsCategories = useMemo(
    () => statsData?.categories.filter(category => visibleCategoryCodes.has(category.category_code)) ?? [],
    [statsData, visibleCategoryCodes],
  )
  const visibleStatsRules = useMemo(
    () => statsData?.rules.filter(rule => !!rule.category_code && visibleCategoryCodes.has(rule.category_code)) ?? [],
    [statsData, visibleCategoryCodes],
  )

  const canEditRuleStat = (rule: DispatchRuleStat) => (
    rule.rule_id != null
      && !!rule.field
      && !!rule.match_type
      && !!rule.value
      && !!rule.category_code
      && visibleCategoryCodes.has(rule.category_code)
  )

  const openRuleEdit = (rule: DispatchRuleStat) => {
    setEditingRuleId(rule.rule_id)
    ruleForm.setFieldsValue({
      category_code: rule.category_code,
      platform: rule.platform,
      field: rule.field,
      match_type: rule.match_type,
      value: rule.value,
      item_name_keyword: rule.item_name_keyword,
      priority: rule.priority ?? 100,
      is_active: rule.is_active !== 0,
    })
    setEditDrawerOpen(true)
  }

  const handleRuleEditSubmit = async () => {
    if (!editingRuleId) return
    const vals = await ruleForm.validateFields()
    await updateDispatchRule(editingRuleId, normalizeRuleValues(vals))
    setEditDrawerOpen(false)
    if (currentStatsBatch) await refreshStats(currentStatsBatch.id)
    onRulesChanged()
    message.success('规则已保存，重新分发后对分发结果生效。')
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', width: 60 },
    { title: '文件名', dataIndex: 'filename', ellipsis: true },
    {
      title: '平台', dataIndex: 'platform', width: 80,
      render: (v: string) => <Tag color="blue">{v}</Tag>
    },
    { title: '月份范围', dataIndex: 'month_range', width: 120 },
    { title: '数据量', dataIndex: 'row_count', width: 80 },
    {
      title: '分发状态', width: 180,
      render: (_: unknown, row: DispatchFileRow) => {
        const batch = row.is_batch && row.batch_key ? batchByKey[row.batch_key] : batchByFile[row.id]
        if (runningKeys.has(row.is_batch && row.batch_key ? `batch:${row.batch_key}` : `file:${row.id}`)) return <Tag color="processing">分发中...</Tag>
        if (!batch) return <Tag>未分发</Tag>
        return (
          <Space direction="vertical" size={0}>
            <Tag color={batch.dispatched_rows ? 'green' : 'orange'}>{batch.dispatched_rows ? '已分发' : '已执行（零命中）'}</Tag>
            <Text type="secondary" style={{ fontSize: 12 }}>
              {batch.finished_at || '-'}
            </Text>
          </Space>
        )
      }
    },
    {
      title: '操作', width: 260,
      render: (_: unknown, row: DispatchFileRow) => {
        const batch = row.is_batch && row.batch_key ? batchByKey[row.batch_key] : batchByFile[row.id]
        const runKey = row.is_batch && row.batch_key ? `batch:${row.batch_key}` : `file:${row.id}`
        return (
          <Space>
            <Button
              type="link" size="small" icon={<PlayCircleOutlined />}
              loading={runningKeys.has(runKey)}
              onClick={() => handleRun(row)}
            >
              {batch ? '重新分发' : '执行分发'}
            </Button>
            {batch && (
              <>
                <Button type="link" size="small" onClick={() => handleShowStats(batch)}>
                  查看明细
                </Button>
              </>
            )}
          </Space>
        )
      }
    },
  ]

  return (
    <>
      <Table
        rowKey={(row) => row.is_batch && row.batch_key ? `batch-${row.batch_key}` : `file-${row.id}`}
        dataSource={fileRows}
        columns={columns}
        size="small"
        pagination={{ pageSize: 20 }}
      />
      <Modal
        title="分发明细"
        open={statsVisible}
        onCancel={() => setStatsVisible(false)}
        footer={null}
        width={960}
      >
        {statsData && (
          <>
            <Descriptions size="small" column={hasCategoryRestriction ? 2 : 3} style={{ marginBottom: 12 }}>
              <Descriptions.Item label="总行数（整批）">{statsData.total_rows}</Descriptions.Item>
              <Descriptions.Item label={hasCategoryRestriction ? '分发结果数（可见品类）' : '分发结果数（全部品类）'}>
                {statsData.dispatched_rows}
              </Descriptions.Item>
              <Descriptions.Item label="未命中（整批）">
                {statsData.unmatched_rows && statsData.unmatched_rows > 0 ? (
                  <Button type="link" size="small" style={{ padding: 0 }} onClick={openUnmatchedModal}>
                    {statsData.unmatched_rows} 条
                  </Button>
                ) : (
                  `${statsData.unmatched_rows ?? 0} 条`
                )}
              </Descriptions.Item>
              {hasCategoryRestriction && statsData.other_category_rows != null && (
                <Descriptions.Item label="仅命中无权限品类">
                  {statsData.other_category_rows} 条
                </Descriptions.Item>
              )}
            </Descriptions>
            {hasCategoryRestriction && (
              <Alert
                type="warning"
                showIcon
                style={{ marginBottom: 12 }}
                message="当前账号仅可查看已授权品类的分发结果"
                description={[
                  '总行数和未命中数为整批数据统计，分发结果数及下方明细仅包含您有权限查看的品类。',
                  (statsData.other_category_rows ?? 0) > 0
                    ? `另有 ${statsData.other_category_rows} 条原始数据仅分发到无权限品类（按原始行去重），详情已隐藏。这些数据已命中规则，不计入“未命中”。`
                    : '“未命中”指整批中未命中任何分发规则的原始数据，不包含已分发但无权限查看的数据。',
                  '如需查看其他品类，请联系管理员开通相应品类权限。',
                ].join('')}
              />
            )}
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              message="同一原始行可分发到多个品类；分发结果数按品类分别计数，可能大于原始行数，不能直接与未命中数相加核对总行数。同一品类命中多条规则时只记录优先级最高的规则。规则内容为当前配置，修改规则后需重新分发才会改变命中结果。"
            />
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              message="分发完成后，命中的数据会进入清洗任务页的待入清洗队列。请在清洗任务页按品类、平台和月份创建或追加清洗任务。"
            />
            <Table<DispatchCategoryStat>
              size="small"
              rowKey={row => row.category_code || 'unknown'}
              dataSource={visibleStatsCategories}
              pagination={false}
              locale={{ emptyText: hasCategoryRestriction ? '当前账号有权限的品类暂无分发结果；其他品类结果可能因权限限制未展示。' : '该批次暂无分发结果' }}
              expandable={{
                rowExpandable: category => visibleStatsRules.some(rule => rule.category_code === category.category_code),
                expandedRowRender: category => (
                  <Table<DispatchRuleStat>
                    size="small"
                    rowKey={(row, index) => `${row.rule_id ?? 'missing'}-${row.category_code ?? 'none'}-${index}`}
                    dataSource={visibleStatsRules.filter(rule => rule.category_code === category.category_code)}
                    pagination={false}
                    columns={[
                      { title: 'ID', width: 70, dataIndex: 'rule_id', render: (v: number | null) => v ?? '-' },
                      { title: '规则', render: (_: unknown, row) => formatRuleDescription(row) },
                      {
                        title: 'AND 条件', width: 160, dataIndex: 'item_name_keyword',
                        render: (v: string | null) => formatItemNameKeyword(v)
                      },
                      { title: '平台', width: 90, dataIndex: 'platform', render: (v: string | null) => formatPlatform(v) },
                      { title: '优先级', width: 90, dataIndex: 'priority', render: (v: number | null) => v ?? '-' },
                      { title: '规则命中', width: 100, dataIndex: 'count' },
                      { title: '分发归因', width: 100, dataIndex: 'assigned_count', render: (v: number | undefined) => v ?? '-' },
                      {
                        title: '操作', width: 80,
                        render: (_: unknown, row) => canEditRuleStat(row)
                          ? <Button type="link" size="small" onClick={() => openRuleEdit(row)}>编辑</Button>
                          : null
                      },
                    ]}
                  />
                ),
              }}
              columns={[
                { title: '品类', dataIndex: 'category_name', render: (v: string | null) => v || '未知品类' },
                { title: '品类编码', dataIndex: 'category_code', width: 160 },
                { title: '行数', dataIndex: 'count', width: 100 },
                {
                  title: '平台分布', width: 220,
                  render: (_: unknown, row) => {
                    const platforms = row.platforms ?? []
                    if (!platforms.length) return <Text type="secondary">-</Text>
                    return (
                      <Space size={[4, 4]} wrap>
                        {platforms.map(item => (
                          <Tag key={item.platform ?? 'unknown'} color="blue">
                            {formatDataPlatform(item.platform)} {item.count}
                          </Tag>
                        ))}
                      </Space>
                    )
                  }
                },
              ]}
            />
          </>
        )}
      </Modal>
      <Modal
        title="未识别明细"
        open={unmatchedVisible}
        onCancel={() => setUnmatchedVisible(false)}
        footer={null}
        width={1200}
      >
        <Input.Search
          allowClear
          value={unmatchedSearchInput}
          placeholder="搜索商品ID / 商品名称"
          style={{ width: 320, marginBottom: 12 }}
          onChange={e => setUnmatchedSearchInput(e.target.value)}
          onSearch={value => {
            setUnmatchedKeyword(value.trim())
            setUnmatchedPage(1)
          }}
        />
        <Table<DispatchUnmatchedRow>
          size="small"
          rowKey="id"
          loading={unmatchedLoading}
          dataSource={unmatchedData?.items ?? []}
          scroll={{ x: 1100 }}
          pagination={{
            current: unmatchedData?.page ?? unmatchedPage,
            pageSize: unmatchedData?.page_size ?? unmatchedPageSize,
            total: unmatchedData?.total ?? 0,
            showSizeChanger: true,
            showTotal: total => `共 ${total} 条`,
            onChange: (page, pageSize) => {
              setUnmatchedPage(page)
              setUnmatchedPageSize(pageSize)
            },
          }}
          columns={[
            { title: '商品ID', dataIndex: 'item_id', width: 120, render: (v: string | null) => v || '-' },
            { title: '商品名称', dataIndex: 'item_name', width: 220, ellipsis: true, render: (v: string | null) => v || '-' },
            { title: '平台', dataIndex: 'platform', width: 80, render: (v: string | null) => v || '-' },
            { title: '月份', dataIndex: 'month', width: 80, render: (v: number | null) => v ?? '-' },
            { title: '类目层级', width: 220, render: (_: unknown, row) => formatCategoryPath(row) },
            { title: '品牌原始值', dataIndex: 'brand_raw', width: 120, render: (v: string | null) => v || '-' },
            { title: '店铺名', dataIndex: 'shop_name', width: 140, ellipsis: true, render: (v: string | null) => v || '-' },
            { title: '价格', dataIndex: 'price', width: 90, render: (v: number | null) => v ?? '-' },
            { title: '销量', dataIndex: 'sales_qty', width: 90, render: (v: number | null) => v ?? '-' },
            { title: '销额', dataIndex: 'sales_amount', width: 100, render: (v: number | null) => v ?? '-' },
          ]}
        />
      </Modal>
      <Drawer
        title="编辑规则"
        open={editDrawerOpen}
        onClose={() => setEditDrawerOpen(false)}
        width={420}
        extra={(
          <Space>
            <Button onClick={() => setEditDrawerOpen(false)}>取消</Button>
            <Button type="primary" onClick={handleRuleEditSubmit}>保存</Button>
          </Space>
        )}
      >
        <Form form={ruleForm} layout="vertical">
          <RuleFormItems categoryOptions={visibleCategories} />
        </Form>
      </Drawer>
    </>
  )
}

// ─── Tab 2: 分发结果下载 ──────────────────────────────────────
function DispatchExportTab({ visibleCategories }: { visibleCategories: CategoryOption[] }) {
  const [categoryCode, setCategoryCode] = useState<string | undefined>()
  const [platform, setPlatform] = useState<string | undefined>()
  const [months, setMonths] = useState<number[]>([])
  const [periodType, setPeriodType] = useState<'month' | 'week'>('month')
  const [weeks, setWeeks] = useState<number[]>([])
  const { data: rawTimeFilters } = useRequest(() => getRawFilters().then(r => r.data as { months?: number[] }))
  const [exporting, setExporting] = useState(false)
  const [downloadingToken, setDownloadingToken] = useState<string | null>(null)
  const [exportJobsPage, setExportJobsPage] = useState(1)
  const [exportJobsPageSize, setExportJobsPageSize] = useState(50)
  const categoryOptions = visibleCategories
  const visibleCategoryCodes = useMemo(
    () => new Set(categoryOptions.map(category => category.value)),
    [categoryOptions],
  )
  const { data: exportJobsData, loading: exportJobsLoading, refresh: refreshExportJobs } = useRequest(
    () => listDispatchExportJobs({ page: exportJobsPage, page_size: exportJobsPageSize }),
    { pollingInterval: 10000, refreshDeps: [exportJobsPage, exportJobsPageSize] }
  )
  const exportJobs = exportJobsData?.data.items ?? []
  useEffect(() => {
    if (categoryCode && !visibleCategoryCodes.has(categoryCode)) {
      setCategoryCode(undefined)
    }
  }, [categoryCode, visibleCategoryCodes])
  const exportJobsInitialLoading = exportJobsLoading && !exportJobsData

  const refreshFirstExportJobsPage = () => {
    if (exportJobsPage === 1) {
      refreshExportJobs()
    } else {
      setExportJobsPage(1)
    }
  }

  const handleExport = async () => {
    if (!categoryCode && !platform && months.length === 0) {
      message.warning('请至少选择品类、平台或月份后再创建导出任务')
      return
    }
    setExporting(true)
    try {
      await createDispatchExportJob({ category_code: categoryCode, platform, months, period_type: periodType, weeks: periodType === 'week' ? weeks : [] })
      message.success('导出任务已创建，可在列表查看进度')
      refreshFirstExportJobsPage()
    } catch {
      // API interceptor already shows the backend error message.
    } finally {
      setExporting(false)
    }
  }

  const handleDeleteExportJob = async (jobId: number) => {
    try {
      await deleteDispatchExportJob(jobId)
      message.success('已删除')
      refreshFirstExportJobsPage()
    } catch {
      // API interceptor already shows the backend error message.
    }
  }

  const handleDownloadExportJob = async (downloadUrl: string, filename?: string | null) => {
    const tokenPrefix = '/api/dispatch/export/download/'
    if (!downloadUrl.startsWith(tokenPrefix)) {
      message.error('导出失败，下载链接不合法')
      return
    }
    const token = downloadUrl.slice(tokenPrefix.length)
    if (!token) {
      message.error('导出失败，未返回下载链接')
      return
    }

    setDownloadingToken(token)
    try {
      const response = await downloadDispatchExport(token)
      const url = window.URL.createObjectURL(new Blob([response.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
      const a = document.createElement('a')
      document.body.appendChild(a)
      a.href = url
      a.download = filename || 'dispatch_export.xlsx'
      a.click()
      document.body.removeChild(a)
      setTimeout(() => window.URL.revokeObjectURL(url), 100)
    } catch {
      message.error('导出失败，请重试')
    } finally {
      setDownloadingToken(null)
    }
  }

  const statusMeta: Record<DispatchExportJob['status'], { label: string; color: string }> = {
    pending: { label: '等待中', color: 'default' },
    running: { label: '导出中', color: 'processing' },
    done: { label: '已完成', color: 'success' },
    error: { label: '失败', color: 'error' },
  }

  const exportJobColumns = [
    { title: '任务ID', dataIndex: 'job_id', width: 90 },
    { title: '粒度 / 周次', width: 170, render: (_: unknown, row: DispatchExportJob) => row.period_type === 'week' ? `周度：${row.weeks?.length ? row.weeks.map(week => formatWeek(week)).join('、') : '全部周次'}` : '月度' },
    {
      title: '月份', dataIndex: 'months', width: 180,
      render: (values: number[] | null, row: DispatchExportJob) => {
        const text = formatMonths(values, row.month)
        return text || <Text type="secondary">不限</Text>
      }
    },
    {
      title: '品类', dataIndex: 'category_code', width: 150,
      render: (value: string | null) => value ? (categoryOptions.find(option => option.value === value)?.label ?? value) : <Text type="secondary">不限</Text>
    },
    {
      title: '平台', dataIndex: 'platform', width: 100,
      render: (value: string | null) => value ? <Tag color="blue">{formatPlatform(value)}</Tag> : <Text type="secondary">不限</Text>
    },
    {
      title: '状态', dataIndex: 'status', width: 100,
      render: (value: DispatchExportJob['status']) => {
        const meta = statusMeta[value] ?? { label: value, color: 'default' }
        return <Tag color={meta.color}>{meta.label}</Tag>
      }
    },
    {
      title: '进度', dataIndex: 'progress', width: 180,
      render: (value: number, row: DispatchExportJob) => (
        <Progress percent={value ?? 0} size="small" status={row.status === 'error' ? 'exception' : row.status === 'done' ? 'success' : 'active'} />
      )
    },
    {
      title: '创建时间', dataIndex: 'created_at', width: 170,
      render: (value: string | null) => value ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : '-'
    },
    {
      title: '下载人', dataIndex: 'downloaders', width: 220,
      render: (value: string[] | null) => {
        const downloaders = Array.isArray(value) ? value.filter(Boolean) : []
        return downloaders.length ? downloaders.join('、') : <Text type="secondary">—</Text>
      }
    },
    {
      title: '文件名', dataIndex: 'filename', ellipsis: true,
      render: (value: string | null) => value || <Text type="secondary">生成中</Text>
    },
    {
      title: '操作', key: 'action', width: 220, fixed: 'right' as const,
      render: (_: unknown, row: DispatchExportJob) => (
        <Space>
          <Button size="small" onClick={refreshExportJobs}>刷新</Button>
          {row.status === 'done' && row.download_url && (() => {
            const downloadToken = row.download_url.slice('/api/dispatch/export/download/'.length)
            return (
              <Button size="small" type="link" icon={<DownloadOutlined />} loading={downloadingToken === downloadToken} onClick={() => handleDownloadExportJob(row.download_url as string, row.filename)}>下载</Button>
            )
          })()}
          {row.status === 'error' && row.error_msg && (
            <Button size="small" type="link" danger onClick={() => Modal.error({ title: '导出失败', content: row.error_msg })}>原因</Button>
          )}
          <Popconfirm
            title="确认删除该下载记录？"
            description="将同步删除已生成的导出文件，旧下载链接将不可用。"
            okText="删除"
            cancelText="取消"
            onConfirm={() => handleDeleteExportJob(row.job_id)}
          >
            <Button size="small" type="link" danger icon={<DeleteOutlined />}>删除</Button>
          </Popconfirm>
        </Space>
      )
    },
  ]

  return (
    <>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="按品类和平台下载当前分发结果池。系统会按每个上传文件的最新已完成分发批次取数，多个文件命中的数据会串联导出。"
      />
      <Space wrap>
        <Select aria-label="数据粒度" value={periodType} style={{ width: 100 }} options={[{ value: 'month', label: '月度' }, { value: 'week', label: '周度' }]} onChange={value => { setPeriodType(value); setWeeks([]) }} />
        {periodType === 'week' && <YearWeekSelect multiple label="导出周次" value={weeks} onChange={value => setWeeks(Array.isArray(value) ? value : [])} />}
        <Select
          mode="multiple"
          allowClear
          showSearch
          placeholder="选择月份"
          style={{ width: 220 }}
          value={months}
          optionFilterProp="label"
          maxTagCount="responsive"
          options={Array.from(new Set([...(rawTimeFilters?.months ?? []), ...Array.from({ length: 36 }, (_, index) => Number(dayjs().subtract(index, 'month').format('YYYYMM')))]))
            .sort((a, b) => b - a).map(value => ({ value, label: formatMonth(value) }))}
          onChange={(values) => setMonths([...values].sort((a, b) => a - b))}
        />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          placeholder="选择品类"
          style={{ width: 220 }}
          value={categoryCode}
          onChange={setCategoryCode}
          options={categoryOptions}
        />
        <Select
          allowClear
          placeholder="选择平台"
          style={{ width: 160 }}
          value={platform}
          onChange={setPlatform}
          options={PLATFORM_OPTIONS}
        />
        <Button
          type="primary"
          icon={<DownloadOutlined />}
          loading={exporting}
          onClick={handleExport}
        >
          创建导出任务
        </Button>
      </Space>
      <Text type="secondary" style={{ display: 'block', marginTop: 12 }}>
        至少选择品类、平台或月份后再导出；月份按原始数据月份 YYYYMM 筛选；如导出范围内包含多个上传模板，会按模板分 Sheet。
      </Text>
      <div style={{ marginTop: 24 }}>
        <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 12 }}>
          <Text strong>导出任务列表</Text>
          <Button onClick={refreshExportJobs} loading={exportJobsInitialLoading}>刷新列表</Button>
        </Space>
        <Table
          rowKey="job_id"
          size="small"
          bordered
          loading={exportJobsInitialLoading}
          columns={exportJobColumns}
          dataSource={exportJobs}
          pagination={{
            current: exportJobsPage,
            pageSize: exportJobsPageSize,
            total: exportJobs.length,
            showSizeChanger: true,
            showTotal: total => `共 ${total} 条`,
            onChange: (page, pageSize) => {
              setExportJobsPage(page)
              setExportJobsPageSize(pageSize)
            },
          }}
          scroll={{ x: 1320 }}
          locale={{ emptyText: '暂无导出任务' }}
        />
      </div>
    </>
  )
}

// ─── Tab 3: 批量补分发 ────────────────────────────────────────
function DispatchRedispatchTab({ visibleCategories, refreshVersion }: { visibleCategories: CategoryOption[]; refreshVersion: number }) {
  const [selectedBatchIds, setSelectedBatchIds] = useState<number[]>([])
  const [targetCategory, setTargetCategory] = useState<string | undefined>()
  const [skipContained, setSkipContained] = useState(false)
  const [creating, setCreating] = useState(false)
  const [jobsPage, setJobsPage] = useState(1)
  const [jobsPageSize, setJobsPageSize] = useState(20)
  const [detailVisible, setDetailVisible] = useState(false)
  const [detailJob, setDetailJob] = useState<DispatchRedispatchJob | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)
  const categoryOptions = visibleCategories
  const visibleCategoryCodes = useMemo(
    () => new Set(categoryOptions.map(category => category.value)),
    [categoryOptions],
  )

  const { data: filesData } = useRequest(() => listUploadFiles().then(r => r.data as UploadFile[]))
  const { data: batchesData, loading: batchesLoading } = useRequest(
    () => listDispatchBatches().then(r => r.data as DispatchBatch[]),
    { refreshDeps: [refreshVersion] }
  )
  const fileById = useMemo(() => {
    const map = new Map<number, UploadFile>()
    for (const file of filesData ?? []) map.set(file.id, file)
    return map
  }, [filesData])

  const { data: jobsData, loading: jobsLoading, refresh: refreshJobs } = useRequest(
    () => listDispatchRedispatchJobs({ page: jobsPage, page_size: jobsPageSize }).then(r => r.data),
    { pollingInterval: 5000, refreshDeps: [jobsPage, jobsPageSize] }
  )
  const jobs = useMemo(
    () => (jobsData?.items ?? []).filter(job => visibleCategoryCodes.has(job.category_code)),
    [jobsData, visibleCategoryCodes],
  )
  const jobsInitialLoading = jobsLoading && !jobsData

  useEffect(() => {
    if (targetCategory && !visibleCategoryCodes.has(targetCategory)) {
      setTargetCategory(undefined)
    }
  }, [targetCategory, visibleCategoryCodes])

  const refreshFirstJobsPage = () => {
    if (jobsPage === 1) refreshJobs()
    else setJobsPage(1)
  }

  const handleCreate = async () => {
    if (selectedBatchIds.length === 0) {
      message.warning('请至少选择一个分发批次')
      return
    }
    if (!targetCategory) {
      message.warning('请选择目标品类')
      return
    }
    Modal.confirm({
      title: '确认创建补分发任务？',
      content: `将针对「${categoryOptions.find(o => o.value === targetCategory)?.label ?? targetCategory}」对选中的 ${selectedBatchIds.length} 个分发批次对应文件重新分发，每个文件会生成新的分发批次，原批次不受影响。${skipContained ? '最新已完成批次已包含该品类的文件将跳过。' : ''}`,
      okText: '创建',
      cancelText: '取消',
      onOk: async () => {
        setCreating(true)
        try {
          await createDispatchRedispatchJob({
            batch_ids: selectedBatchIds,
            category_code: targetCategory,
            skip_contained: skipContained,
          })
          message.success('补分发任务已创建，可在下方任务列表查看进度')
          setSelectedBatchIds([])
          refreshFirstJobsPage()
        } catch {
          // API interceptor already shows the backend error message.
        } finally {
          setCreating(false)
        }
      },
    })
  }

  const handleShowDetail = async (job: DispatchRedispatchJob) => {
    setDetailVisible(true)
    setDetailJob(job)
    await refreshDetail(job.id)
  }

  const refreshDetail = async (jobId: number) => {
    setDetailLoading(true)
    try {
      const res = await getDispatchRedispatchJob(jobId)
      setDetailJob(res.data)
    } catch {
      // ignore
    } finally {
      setDetailLoading(false)
    }
  }

  const jobStatusMeta: Record<DispatchRedispatchJob['status'], { label: string; color: string }> = {
    pending: { label: '等待中', color: 'default' },
    running: { label: '执行中', color: 'processing' },
    done: { label: '已完成', color: 'success' },
    error: { label: '失败', color: 'error' },
  }

  const itemStatusMeta: Record<DispatchRedispatchItem['status'], { label: string; color: string }> = {
    pending: { label: '等待中', color: 'default' },
    running: { label: '执行中', color: 'processing' },
    done: { label: '成功', color: 'success' },
    error: { label: '失败', color: 'error' },
    skipped: { label: '已跳过', color: 'warning' },
  }

  const batchColumns = [
    { title: '批次ID', dataIndex: 'id', width: 80 },
    {
      title: '文件名', dataIndex: 'file_id', ellipsis: true,
      render: (fileId: number | null) => {
        if (!fileId) return '-'
        const file = fileById.get(fileId)
        return file?.filename ?? `文件 ${fileId}`
      }
    },
    {
      title: '平台', dataIndex: 'file_id', width: 80,
      render: (fileId: number | null) => {
        const file = fileId ? fileById.get(fileId) : undefined
        return file?.platform ? <Tag color="blue">{file.platform}</Tag> : '-'
      }
    },
    {
      title: '月份范围', dataIndex: 'file_id', width: 120,
      render: (fileId: number | null) => {
        const file = fileId ? fileById.get(fileId) : undefined
        return file?.month_range ?? '-'
      }
    },
    {
      title: '状态', dataIndex: 'status', width: 80,
      render: (value: string) => value === 'done' ? <Tag color="green">已完成</Tag> : <Tag>{value}</Tag>
    },
    { title: '批次结果数', dataIndex: 'dispatched_rows', width: 100, render: (v: number | null) => v ?? 0 },
    {
      title: '创建时间', dataIndex: 'created_at', width: 170,
      render: (value: string | null) => value ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : '-'
    },
  ]

  const jobColumns = [
    { title: '任务ID', dataIndex: 'id', width: 90 },
    {
      title: '品类', dataIndex: 'category_code', width: 130,
      render: (value: string, row: DispatchRedispatchJob) => row.category_name ?? (categoryOptions.find(o => o.value === value)?.label ?? value)
    },
    {
      title: '状态', dataIndex: 'status', width: 100,
      render: (value: DispatchRedispatchJob['status']) => {
        const meta = jobStatusMeta[value] ?? { label: value, color: 'default' }
        return <Tag color={meta.color}>{meta.label}</Tag>
      }
    },
    {
      title: '进度', key: 'progress', width: 240,
      render: (_: unknown, row: DispatchRedispatchJob) => {
        const done = row.done_batches ?? 0
        const total = row.total_batches ?? 0
        const percent = total > 0 ? Math.round(done / total * 100) : 0
        return (
          <Space direction="vertical" size={0}>
            <Progress percent={percent} size="small" status={row.status === 'error' ? 'exception' : row.status === 'done' ? 'success' : 'active'} />
            <Text type="secondary" style={{ fontSize: 12 }}>
              成功 {row.success_batches ?? 0} / 失败 {row.failed_batches ?? 0} / 跳过 {row.skipped_batches ?? 0} / 共 {total}
            </Text>
          </Space>
        )
      }
    },
    {
      title: '跳过已含品类', dataIndex: 'skip_contained', width: 100,
      render: (v: number) => (v ? <Tag color="orange">是</Tag> : <Tag>否</Tag>)
    },
    { title: '创建人', dataIndex: 'created_by', width: 100, render: (v: string | null) => v || '-' },
    {
      title: '创建时间', dataIndex: 'created_at', width: 170,
      render: (value: string | null) => value ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : '-'
    },
    {
      title: '操作', key: 'action', width: 160, fixed: 'right' as const,
      render: (_: unknown, row: DispatchRedispatchJob) => (
        <Space>
          <Button type="link" size="small" onClick={() => handleShowDetail(row)}>详情</Button>
          {row.status === 'error' && row.error_msg && (
            <Button type="link" size="small" danger onClick={() => Modal.error({ title: '任务失败', content: row.error_msg })}>原因</Button>
          )}
        </Space>
      )
    },
  ]

  const itemColumns = [
    { title: '批次ID', dataIndex: 'batch_id', width: 90 },
    { title: '文件名', dataIndex: 'filename', ellipsis: true, render: (v: string | null) => v || '-' },
    {
      title: '状态', dataIndex: 'status', width: 90,
      render: (value: DispatchRedispatchItem['status']) => {
        const meta = itemStatusMeta[value] ?? { label: value, color: 'default' }
        return <Tag color={meta.color}>{meta.label}</Tag>
      }
    },
    { title: '新批次ID', dataIndex: 'new_batch_id', width: 90, render: (v: number | null) => v ?? '-' },
    { title: '目标品类结果数', dataIndex: 'category_count', width: 110, render: (v: number | null) => v ?? 0 },
    { title: '批次结果数', dataIndex: 'dispatched_rows', width: 110, render: (v: number | null) => v ?? 0 },
    { title: '未匹配数', dataIndex: 'unmatched_rows', width: 90, render: (v: number | null) => v ?? 0 },
    {
      title: '错误信息', dataIndex: 'error_msg', ellipsis: true,
      render: (v: string | null) => v ? <Text type="danger">{v}</Text> : '-'
    },
    {
      title: '完成时间', dataIndex: 'finished_at', width: 170,
      render: (value: string | null) => value ? dayjs(value).format('YYYY-MM-DD HH:mm:ss') : '-'
    },
  ]

  return (
    <>
      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 16 }}
        message="新增品类并配置分发规则后，可勾选历史分发批次，针对目标品类批量补分发。补分发会生成新的分发批次，原批次及既有品类结果不受影响。"
      />
      <Space style={{ marginBottom: 12 }} wrap>
        <Select
          placeholder="选择目标品类"
          showSearch
          optionFilterProp="label"
          style={{ width: 220 }}
          value={targetCategory}
          onChange={setTargetCategory}
          options={categoryOptions}
        />
        <Switch
          checked={skipContained}
          onChange={setSkipContained}
          checkedChildren="跳过已含该品类"
          unCheckedChildren="不跳过"
        />
        <Button
          type="primary"
          icon={<PlayCircleOutlined />}
          loading={creating}
          disabled={selectedBatchIds.length === 0 || !targetCategory}
          onClick={handleCreate}
        >
          创建补分发任务{selectedBatchIds.length > 0 ? `（已选 ${selectedBatchIds.length} 个批次）` : ''}
        </Button>
      </Space>
      <Table
        rowKey="id"
        size="small"
        bordered
        loading={batchesLoading}
        columns={batchColumns}
        dataSource={batchesData ?? []}
        rowSelection={{
          selectedRowKeys: selectedBatchIds,
          onChange: (keys) => setSelectedBatchIds(keys as number[]),
        }}
        pagination={{ pageSize: 10 }}
        scroll={{ x: 1000 }}
        locale={{ emptyText: '暂无分发批次' }}
      />
      <div style={{ marginTop: 24 }}>
        <Space style={{ width: '100%', justifyContent: 'space-between', marginBottom: 12 }}>
          <Text strong>补分发任务列表</Text>
          <Button onClick={refreshFirstJobsPage} loading={jobsInitialLoading}>刷新列表</Button>
        </Space>
        <Table
          rowKey="id"
          size="small"
          bordered
          loading={jobsInitialLoading}
          columns={jobColumns}
          dataSource={jobs}
          pagination={{
            current: jobsPage,
            pageSize: jobsPageSize,
            total: jobsData?.total ?? 0,
            showSizeChanger: true,
            showTotal: total => `共 ${total} 条`,
            onChange: (page, pageSize) => {
              setJobsPage(page)
              setJobsPageSize(pageSize)
            },
          }}
          scroll={{ x: 1200 }}
          locale={{ emptyText: '暂无补分发任务' }}
        />
      </div>
      <Drawer
        title={`补分发任务 #${detailJob?.id ?? ''} 详情`}
        open={detailVisible}
        onClose={() => setDetailVisible(false)}
        width={960}
        extra={detailJob ? <Button size="small" loading={detailLoading} onClick={() => refreshDetail(detailJob.id)}>刷新</Button> : null}
      >
        {detailJob && (
          <>
            <Descriptions size="small" column={3} style={{ marginBottom: 12 }}>
              <Descriptions.Item label="品类">{detailJob.category_name ?? detailJob.category_code}</Descriptions.Item>
              <Descriptions.Item label="状态">
                {(() => {
                  const meta = jobStatusMeta[detailJob.status] ?? { label: detailJob.status, color: 'default' }
                  return <Tag color={meta.color}>{meta.label}</Tag>
                })()}
              </Descriptions.Item>
              <Descriptions.Item label="创建人">{detailJob.created_by || '-'}</Descriptions.Item>
              <Descriptions.Item label="成功">{detailJob.success_batches}</Descriptions.Item>
              <Descriptions.Item label="失败">{detailJob.failed_batches}</Descriptions.Item>
              <Descriptions.Item label="跳过">{detailJob.skipped_batches}</Descriptions.Item>
            </Descriptions>
            <Table
              rowKey="id"
              size="small"
              bordered
              loading={detailLoading}
              columns={itemColumns}
              dataSource={detailJob.items ?? []}
              pagination={false}
              scroll={{ x: 1000 }}
              locale={{ emptyText: '暂无批次明细' }}
            />
          </>
        )}
      </Drawer>
    </>
  )
}

// ─── Tab 4: 分发规则 ──────────────────────────────────────────
function DispatchRulesTab({ refreshVersion, visibleCategories, onRulesChanged }: { refreshVersion: number; visibleCategories: CategoryOption[]; onRulesChanged: () => void }) {
  const [filterPlatform, setFilterPlatform] = useState<string | undefined>()
  const [filterCategory, setFilterCategory] = useState<string | undefined>()
  const [modalOpen, setModalOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form] = Form.useForm()
  const categoryOptions = visibleCategories
  const visibleCategoryCodes = useMemo(
    () => new Set(categoryOptions.map(category => category.value)),
    [categoryOptions],
  )

  const { data: rules, refresh } = useRequest(
    () => listDispatchRules({
      ...(filterPlatform ? { platform: filterPlatform } : {}),
      ...(filterCategory ? { category_code: filterCategory } : {}),
    }).then(r => r.data as DispatchRule[]),
    { refreshDeps: [filterPlatform, filterCategory] }
  )

  useEffect(() => {
    if (refreshVersion > 0) refresh()
  }, [refreshVersion, refresh])

  useEffect(() => {
    if (filterCategory && !visibleCategoryCodes.has(filterCategory)) {
      setFilterCategory(undefined)
    }
  }, [filterCategory, visibleCategoryCodes])

  const openCreate = () => {
    setEditingId(null)
    form.resetFields()
    form.setFieldsValue({ priority: 100, is_active: true })
    setModalOpen(true)
  }

  const openEdit = (rule: DispatchRule) => {
    setEditingId(rule.id)
    form.setFieldsValue({ ...rule, is_active: rule.is_active === 1 })
    setModalOpen(true)
  }

  const handleDelete = async (id: number) => {
    await deleteDispatchRule(id)
    message.success('已删除')
    onRulesChanged()
    refresh()
  }

  const handleSubmit = async () => {
    const vals = await form.validateFields()
    const payload = normalizeRuleValues(vals)
    if (editingId) {
      await updateDispatchRule(editingId, payload)
      message.success('已更新')
    } else {
      await createDispatchRule(payload)
      message.success('已新增')
    }
    setModalOpen(false)
    onRulesChanged()
    refresh()
  }

  const visibleRules = useMemo(
    () => (rules ?? []).filter(rule => visibleCategoryCodes.has(rule.category_code)),
    [rules, visibleCategoryCodes],
  )
  const sortedRules = [...visibleRules].sort((a, b) => (
    a.category_code.localeCompare(b.category_code) || a.priority - b.priority || a.id - b.id
  ))

  const columns = [
    {
      title: 'ID', dataIndex: 'id', width: 70,
      sorter: (a: DispatchRule, b: DispatchRule) => a.id - b.id,
    },
    {
      title: '品类', dataIndex: 'category_code', width: 100,
      sorter: (a: DispatchRule, b: DispatchRule) => a.category_code.localeCompare(b.category_code),
      defaultSortOrder: 'ascend' as const,
    },
    {
      title: '平台', dataIndex: 'platform', width: 80,
      render: (v: string | null) => v ? <Tag color="blue">{v}</Tag> : <Text type="secondary">不限</Text>
    },
    {
      title: '字段', dataIndex: 'field', width: 100,
      render: (v: string) => FIELD_OPTIONS.find(o => o.value === v)?.label ?? v
    },
    {
      title: '匹配方式', dataIndex: 'match_type', width: 80,
      render: (v: string) => MATCH_TYPE_OPTIONS.find(o => o.value === v)?.label ?? v
    },
    { title: '匹配值', dataIndex: 'value' },
    { title: 'AND条件', dataIndex: 'item_name_keyword', width: 180, render: (v: string | null) => formatItemNameKeyword(v) },
    { title: '优先级', dataIndex: 'priority', width: 70 },
    {
      title: '启用', dataIndex: 'is_active', width: 60,
      render: (v: number) => <Tag color={v ? 'green' : 'default'}>{v ? '是' : '否'}</Tag>
    },
    {
      title: '操作', width: 100,
      render: (_: unknown, row: DispatchRule) => visibleCategoryCodes.has(row.category_code) ? (
        <Space size={4}>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => openEdit(row)}>编辑</Button>
          <Button type="link" size="small" danger icon={<DeleteOutlined />}
            onClick={() => Modal.confirm({ title: '确认删除该规则？', onOk: () => handleDelete(row.id) })}>
            删除
          </Button>
        </Space>
      ) : null
    },
  ]

  return (
    <>
      <Space style={{ marginBottom: 12 }}>
        <Select
          placeholder="平台筛选" allowClear showSearch optionFilterProp="label" style={{ width: 120 }}
          options={PLATFORM_OPTIONS}
          onChange={v => setFilterPlatform(v || undefined)}
        />
        <Select
          placeholder="品类筛选" allowClear showSearch optionFilterProp="label" style={{ width: 140 }}
          options={categoryOptions}
          onChange={v => setFilterCategory(v || undefined)}
        />
        <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新增规则</Button>
      </Space>
      <Table rowKey="id" dataSource={sortedRules} columns={columns} size="small" pagination={{ pageSize: 20 }} />
      <Text type="secondary" style={{ display: 'block', marginTop: 8 }}>
        共 {sortedRules.length} 条规则
      </Text>

      <Modal
        title={editingId ? '编辑规则' : '新增规则'}
        open={modalOpen}
        onOk={handleSubmit}
        onCancel={() => setModalOpen(false)}
        width={520}
      >
        <Form form={form} layout="vertical">
          <RuleFormItems categoryOptions={categoryOptions} />
        </Form>
      </Modal>
    </>
  )
}

// ─── Tab 5: 规则命中核对 ──────────────────────────────────────
function DispatchRuleCoverageTab({ visibleCategories, refreshVersion }: { visibleCategories: CategoryOption[]; refreshVersion: number }) {
  const [months, setMonths] = useState<number[]>([])
  const [periodType, setPeriodType] = useState<'month' | 'week'>('month')
  const [weeks, setWeeks] = useState<number[]>([])
  const [categoryCodes, setCategoryCodes] = useState<string[]>([])
  const [platforms, setPlatforms] = useState<string[]>([])
  const [onlyEmpty, setOnlyEmpty] = useState(false)

  const { data: rawFilters } = useRequest(
    () => getRawFilters().then(r => r.data as { months?: number[]; platforms?: string[] }),
  )
  const monthOptions = useMemo(
    () => coverageMonths(rawFilters?.months ?? [])
      .map(month => ({ value: month, label: formatMonth(month) })),
    [rawFilters],
  )
  const platformOptions = useMemo(
    () => Array.from(new Set((rawFilters?.platforms ?? []).filter(Boolean).map(platform => String(platform).toLowerCase())))
      .sort()
      .map(platform => ({ value: platform, label: formatDataPlatform(platform) })),
    [rawFilters],
  )

  useEffect(() => {
    if (months.length === 0 && monthOptions.length > 0) {
      setMonths([monthOptions[0].value])
    }
  }, [monthOptions, months.length])

  const { data, loading, refresh, error } = useRequest(
    () => months.length > 0
      ? getDispatchRuleCoverage({
          months,
          period_type: periodType,
          weeks: periodType === 'week' ? weeks : [],
          category_codes: categoryCodes.length > 0 ? categoryCodes : undefined,
          platforms: platforms.length > 0 ? platforms : undefined,
        }).then(r => r.data)
      : Promise.resolve(null),
    { refreshDeps: [months.join(','), categoryCodes.join(','), platforms.join(','), periodType, weeks.join(','), refreshVersion] },
  )

  const rows = useMemo(
    () => onlyEmpty ? (data?.rows ?? []).filter(row => row.is_empty) : (data?.rows ?? []),
    [data, onlyEmpty],
  )

  const columns = [
    { title: 'ID', dataIndex: 'rule_id', width: 70 },
    {
      title: '月度', dataIndex: 'month', width: 100,
      render: (value: number) => formatMonth(value),
      sorter: (a: DispatchRuleCoverageRow, b: DispatchRuleCoverageRow) => a.month - b.month,
    },
    { title: '周次', dataIndex: 'week_of_month', width: 85, render: (v: number) => formatWeek(v) },
    {
      title: '品类', dataIndex: 'category_name', width: 140,
      render: (value: string | null, row: DispatchRuleCoverageRow) => value || row.category_code,
    },
    {
      title: '平台', dataIndex: 'platform', width: 90,
      render: (value: string | null) => formatDataPlatform(value),
    },
    {
      title: '分发规则',
      render: (_: unknown, row: DispatchRuleCoverageRow) => formatRuleDescription(row),
    },
    {
      title: 'AND 条件', dataIndex: 'item_name_keyword', width: 220,
      render: (value: string | null) => formatItemNameKeyword(value),
    },
    { title: '优先级', dataIndex: 'priority', width: 80 },
    {
      title: '分发结果', dataIndex: 'assigned_count', width: 110,
      sorter: (a: DispatchRuleCoverageRow, b: DispatchRuleCoverageRow) => a.assigned_count - b.assigned_count,
      render: (value: number) => value > 0 ? value : <Text type="danger">0</Text>,
    },
    ...[1, 2, 3].map((offset) => ({
      title: `前${offset}月条数`, key: `previous-${offset}`, width: 125,
      sorter: (a: DispatchRuleCoverageRow, b: DispatchRuleCoverageRow) =>
        (a.previous_month_counts?.[offset - 1]?.assigned_count ?? -1) - (b.previous_month_counts?.[offset - 1]?.assigned_count ?? -1),
      render: (_: unknown, row: DispatchRuleCoverageRow) => {
        const value = row.previous_month_counts?.[offset - 1]
        return value ? <Space direction="vertical" size={0}>
          <Text type="secondary" style={{ fontSize: 12 }}>{formatMonth(value.month)}</Text>
          <Text>{value.assigned_count === null ? '—' : value.assigned_count.toLocaleString()}</Text>
        </Space> : '—'
      },
    })),
    {
      title: '状态', dataIndex: 'is_empty', width: 100,
      render: (value: boolean) => value
        ? <Tag color="red">零命中</Tag>
        : <Tag color="green">有数据</Tag>,
    },
  ]

  const renderChange = (row: DispatchMonthlySummary, kind: 'count' | 'sales') => {
    if (!row.has_source) return '—'
    const count = kind === 'count'
    const large = count ? row.count_large_change : row.sales_large_change
    return <Tag color={large ? 'orange' : undefined}>
      {formatCoverageChange(count ? row.assigned_count : row.sales_qty,
        count ? row.previous_assigned_count : row.previous_sales_qty,
        count ? row.count_change_ratio : row.sales_change_ratio)}{large ? ' · 较大变化' : ''}
    </Tag>
  }

  return (
    <>
      <Space wrap style={{ marginBottom: 12 }}>
        <Select aria-label="核对数据粒度" value={periodType} style={{ width: 100 }}
          options={[{ value: 'month', label: '月度' }, { value: 'week', label: '周度' }]}
          onChange={value => { setPeriodType(value); setWeeks([]) }} />
        {periodType === 'week' && <YearWeekSelect multiple label="核对周次" value={weeks} onChange={value => setWeeks(Array.isArray(value) ? value : [])} />}
        <Select
          mode="multiple" allowClear showSearch optionFilterProp="label" maxTagCount="responsive"
          aria-label="核对月份" placeholder="月度" style={{ width: 200 }}
          value={months} options={monthOptions}
          onChange={setMonths}
        />
        <Select
          mode="multiple" allowClear showSearch optionFilterProp="label" maxTagCount="responsive"
          placeholder="品类" style={{ width: 220 }}
          value={categoryCodes} options={visibleCategories}
          onChange={setCategoryCodes}
        />
        <Select
          mode="multiple" allowClear showSearch optionFilterProp="label" maxTagCount="responsive"
          placeholder="平台" style={{ width: 180 }}
          value={platforms} options={platformOptions}
          onChange={setPlatforms}
        />
        <Space>
          <Switch checked={onlyEmpty} onChange={setOnlyEmpty} />
          <Text>只看零命中</Text>
        </Space>
        <Button icon={<ReloadOutlined />} loading={loading} onClick={refresh}>刷新</Button>
      </Space>

      <Alert
        type="info"
        showIcon
        style={{ marginBottom: 12 }}
        message="统计口径：按原始数据的月份和平台列出启用规则，未分发或零命中也展示；命中数按每个文件/上传批次的最新一次已完成分发结果统计；同一类目只计入优先级最高规则的命中，其他规则会显示 0。"
      />

      <Alert type="info" showIcon style={{ marginBottom: 12 }}
        message="汇总含所选月份及各自前3月，遵循当前筛选。销量按原始销量汇总（空值按0），多品类分别计入，含历史和无规则分发。环比变化≥30%或上月0本月非0时提示，供排查参考。前1～3月以每行月份回溯，周度按所选周次月内汇总。—：无源数据；0：未分发或未命中。零命中过滤只影响明细。" />
      {error && <Alert type="error" showIcon message="核对数据加载失败，请刷新重试" style={{ marginBottom: 12 }} />}
      {months.length === 0 ? (
        <Alert type="warning" showIcon message={rawFilters && !monthOptions.length ? '暂无可核对的月份' : '请先选择月份'} />
      ) : !error ? (
        <>
          <Typography.Title level={5}>每月分发条数与销量汇总</Typography.Title>
          <Table<DispatchMonthlySummary>
            aria-label="每月分发汇总" rowKey="month" size="small" loading={loading}
            dataSource={data?.monthly_summary ?? []} pagination={false} scroll={{ x: 800 }}
            style={{ marginBottom: 16 }}
            columns={[
              { title: '月份', dataIndex: 'month', render: (month: number, row: DispatchMonthlySummary) => <Space>{formatMonth(month)}{row.is_selected && <Tag color="blue">所选</Tag>}</Space> },
              { title: '分发条数', dataIndex: 'assigned_count', render: (value: number, row: DispatchMonthlySummary) => row.has_source ? value.toLocaleString() : '—' },
              { title: '条数环比', render: (_: unknown, row: DispatchMonthlySummary) => renderChange(row, 'count') },
              { title: '销量汇总', dataIndex: 'sales_qty', render: (value: number, row: DispatchMonthlySummary) => row.has_source ? value.toLocaleString() : '—' },
              { title: '销量环比', render: (_: unknown, row: DispatchMonthlySummary) => renderChange(row, 'sales') },
            ]}
          />
          <Typography.Title level={5}>逐规则命中明细</Typography.Title>
          {data && data.total === 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 12 }}
              message="当前月份/粒度/平台下没有原始数据，或所选品类没有可用的启用规则"
            />
          )}
          {data && data.total > 0 && (
            <Space style={{ marginBottom: 8 }} wrap>
              <Text>规则组合 {data.total} 条</Text>
              <Text type="danger">零命中 {data.empty_count} 条</Text>
              <Text type="secondary">涉及 {data.empty_rule_count} 个规则</Text>
            </Space>
          )}
          <Table<DispatchRuleCoverageRow>
            rowKey={row => `${row.month}-${row.week_of_month ?? 0}-${row.category_code}-${row.platform ?? 'unknown'}-${row.rule_id}`}
            size="small"
            loading={loading}
            dataSource={rows}
            columns={columns}
            pagination={{ pageSize: 20, showSizeChanger: true, showTotal: total => `共 ${total} 条` }}
            scroll={{ x: 1650 }}
          />
        </>
      ) : null}
    </>
  )
}

// ─── 主页面 ───────────────────────────────────────────────────
export default function DispatchPage() {
  const [linksActive, setLinksActive] = useState(false)
  const [rulesRefreshVersion, setRulesRefreshVersion] = useState(0)
  const notifyRulesChanged = () => setRulesRefreshVersion(v => v + 1)
  const { visibleCategories, loading } = useVisibleCategories()
  const { user } = useAuth()
  const exportCategories = getDispatchExportCategories(user, visibleCategories)

  if (loading) {
    return <Alert type="info" showIcon message="正在加载可用品类" />
  }

  if (visibleCategories.length === 0) {
    return (
      <Alert
        type="warning"
        showIcon
        message="暂无可用品类"
        description="当前账号未配置 category_permissions，无法查看分发页面中的分类内容。"
      />
    )
  }

  return (
    <Tabs
      onChange={key => { setLinksActive(key === 'links'); notifyRulesChanged() }}
      items={[
        { key: 'management', label: '分发管理', children: <DispatchManagementTab onRulesChanged={notifyRulesChanged} visibleCategories={visibleCategories} refreshVersion={rulesRefreshVersion} /> },
        ...(exportCategories.length > 0 ? [{ key: 'export', label: '分发结果下载', children: <DispatchExportTab visibleCategories={exportCategories} /> }] : []),
        { key: 'redispatch', label: '批量补分发', children: <DispatchRedispatchTab visibleCategories={visibleCategories} refreshVersion={rulesRefreshVersion} /> },
        { key: 'rules', label: '分发规则', children: <DispatchRulesTab refreshVersion={rulesRefreshVersion} visibleCategories={visibleCategories} onRulesChanged={notifyRulesChanged} /> },
        { key: 'coverage', label: '规则命中核对', children: <DispatchRuleCoverageTab visibleCategories={visibleCategories} refreshVersion={rulesRefreshVersion} /> },
        { key: 'links', label: '链接核对', children: <LinkCheckTab active={linksActive} categories={visibleCategories}
          formatPlatform={formatDataPlatform} formatMonth={formatMonth} /> },
      ]}
    />
  )
}
