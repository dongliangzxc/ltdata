import { useEffect, useMemo, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import {
  Tabs, Card, Table, Button, Input, Select, Space, Popconfirm,
  Upload, Modal, Form, InputNumber, Tag, message, Alert, Switch,
  Typography,
} from 'antd'
import {
  PlusOutlined, DeleteOutlined, UploadOutlined,
  CheckCircleOutlined, StopOutlined,
} from '@ant-design/icons'
import { useRequest } from 'ahooks'
import {
  listInterventionRules, createInterventionRule, updateInterventionRule, deleteInterventionRule,
  getInterventionRuleCategoryCount, bulkDeleteInterventionRules,
  listBrandAliases, createBrandAlias, importBrandAliases, deleteBrandAlias,
  listMatchRules, createMatchRule, updateMatchRule, deleteMatchRule,
  listFilteredItems, recoverFilteredItem, recoverFilteredItemsBatch,
  listCleanJobs, listModels,
  listAttrRuleCategories, listAttrRules, createAttrRule,
  updateAttrRule, deleteAttrRule,
  getAttrRuleCategoryCount, bulkDeleteAttrRules,
  listCorrectionRules, createCorrectionRule, updateCorrectionRule, deleteCorrectionRule,
  getCorrectionRuleCategoryCount, bulkDeleteCorrectionRules,
  listInterferenceLinks, importInterferenceLinks, deleteInterferenceLink, downloadInterferenceLinkTemplate,
  getInterferenceLinkCategoryCount, bulkDeleteInterferenceLinks,
  deleteSelectedInterferenceLinks, type InterferenceLinkItem,
  listWhiteLabelPolicies, upsertWhiteLabelPolicy, listWhiteLabelModels,
  listWhiteLabelRules, createWhiteLabelRule, updateWhiteLabelRule, deleteWhiteLabelRule,
  type UserProfile, type WhiteLabelModel, type WhiteLabelRule,
} from '../../services/api'
import { useCategoryOptions } from '../../hooks/useCategoryOptions'
import ImportMappingModal from '../../components/ImportMappingModal'
import BulkDeleteByCategory from '../../components/BulkDeleteByCategory'
import SalesQuantityConditionFields from '../../components/SalesQuantityConditionFields'
import { buildSalesCondition, salesConditionToFormValues } from '../../components/salesQuantityCondition'
import { formatModelLabel } from '../../utils/modelLabel'
import { snapshotInterferenceSelection, validInterferenceImportTime } from './interferenceSelection'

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

// ══════════════════════════════════════════════
// Tab 1: 清洗干预规则
// ══════════════════════════════════════════════
function splitLines(value?: string) {
  return (value ?? '')
    .split(/[,，\n]/)
    .map(item => item.trim())
    .filter(Boolean)
}

function conditionsToFormValues(conditions: Record<string, any>) {
  const price = conditions.reference_price ?? {}
  return {
    ...salesConditionToFormValues(conditions.sales_qty),
    brand_in_text: (conditions.brand_in ?? []).join('\n'),
    shop_name_in_text: (conditions.shop_name_in ?? []).join('\n'),
    item_name_contains_text: (conditions.item_name_contains_any ?? []).join('\n'),
    item_name_not_contains_text: (conditions.item_name_not_contains_any ?? []).join('\n'),
    category_name_contains_text: (conditions.category_name_contains_any ?? []).join('\n'),
    price_enabled: Boolean(conditions.reference_price),
    price_op: price.op ?? 'gt',
    price_value: price.value,
    price_min: price.min,
    price_max: price.max,
  }
}

function buildConditions(values: Record<string, any>) {
  const conditions: Record<string, any> = {}
  const sales = buildSalesCondition(values)
  if (sales) conditions.sales_qty = sales
  const brandIn = splitLines(values.brand_in_text)
  const shopNames = splitLines(values.shop_name_in_text)
  const nameContains = splitLines(values.item_name_contains_text)
  const nameNotContains = splitLines(values.item_name_not_contains_text)
  const categoryNameContains = splitLines(values.category_name_contains_text)
  if (brandIn.length) conditions.brand_in = brandIn
  if (shopNames.length) conditions.shop_name_in = shopNames
  if (nameContains.length) conditions.item_name_contains_any = nameContains
  if (nameNotContains.length) conditions.item_name_not_contains_any = nameNotContains
  if (categoryNameContains.length) conditions.category_name_contains_any = categoryNameContains
  if (values.price_enabled) {
    if (values.price_op === 'between') {
      conditions.reference_price = { op: 'between', min: values.price_min, max: values.price_max }
    } else {
      conditions.reference_price = { op: values.price_op, value: values.price_value }
    }
  }
  return conditions
}

function InterventionRuleTab() {
  const [modalOpen, setModalOpen] = useState(false)
  const [editing, setEditing] = useState<Record<string, any> | null>(null)
  const [filterCategory, setFilterCategory] = useState<string | undefined>()
  const [saving, setSaving] = useState(false)
  const [form] = Form.useForm()
  const currentUser = readStoredUser()
  const { options: categoryOptions } = useCategoryOptions()
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter(c => allowed.has(c.value))
  }, [categoryOptions, currentUser])
  const { data, loading, refresh } = useRequest(
    () => listInterventionRules(filterCategory ? { category_code: filterCategory } : undefined).then(r => r.data),
    { refreshDeps: [filterCategory] }
  )

  const openCreate = () => {
    setEditing(null)
    form.resetFields()
    form.setFieldsValue({ action: 'filter', priority: 100, price_op: 'gt', price_enabled: false, ...salesConditionToFormValues() })
    setModalOpen(true)
  }

  const openEdit = (row: Record<string, any>) => {
    setEditing(row)
    form.resetFields()
    form.setFieldsValue({
      name: row.name,
      category_code: row.category_code,
      action: row.action,
      priority: row.priority,
      ...conditionsToFormValues(row.conditions ?? {}),
    })
    setModalOpen(true)
  }

  const handleSave = async () => {
    const values = await form.validateFields()
    if (values.price_enabled && values.price_op === 'between' && values.price_min > values.price_max) {
      message.warning('参考价格区间最低价不能大于最高价')
      return
    }
    const conditions = buildConditions(values)
    if (!Object.keys(conditions).length) {
      message.warning('至少填写一个干预条件')
      return
    }
    const payload = {
      name: values.name,
      category_code: values.category_code,
      action: values.action,
      priority: values.priority,
      conditions,
    }
    setSaving(true)
    try {
      if (editing) {
        await updateInterventionRule(editing.id as number, payload)
        message.success('更新成功')
      } else {
        await createInterventionRule(payload)
        message.success('添加成功')
      }
      setModalOpen(false)
      refresh()
    } finally {
      setSaving(false)
    }
  }

  const columns = [
    { title: '优先级', dataIndex: 'priority', width: 80, sorter: (a: { priority: number }, b: { priority: number }) => a.priority - b.priority },
    { title: '规则名称', dataIndex: 'name', width: 180, ellipsis: true },
    { title: '品类', dataIndex: 'category_code', width: 120 },
    { title: '动作', dataIndex: 'action', width: 80,
      render: (v: string) => v === 'allow' ? <Tag color="green">放行</Tag> : <Tag color="red">过滤</Tag> },
    { title: '条件摘要', dataIndex: 'summary', ellipsis: true },
    { title: '状态', dataIndex: 'is_active', width: 80,
      render: (v: number) => v ? <Tag color="green">启用</Tag> : <Tag color="default">禁用</Tag> },
    {
      title: '操作', width: 180,
      render: (_: unknown, row: { id: number; is_active: number }) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEdit(row)}>编辑</Button>
          <Button size="small" onClick={async () => {
            await updateInterventionRule(row.id, { is_active: row.is_active ? 0 : 1 })
            refresh()
          }}>{row.is_active ? '禁用' : '启用'}</Button>
          <Popconfirm title="确认删除？" onConfirm={async () => { await deleteInterventionRule(row.id); refresh() }}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <>
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Alert type="info" showIcon message="清洗干预规则按品类生效，优先级数字越小越先执行。首条命中即决定过滤或放行；未命中任何规则默认保留。" />
        <Space wrap>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新增干预规则</Button>
          <Select
            placeholder="品类筛选"
            allowClear
            style={{ width: 180 }}
            options={visibleCategoryOptions}
            value={filterCategory}
            onChange={v => setFilterCategory(v)}
          />
          <BulkDeleteByCategory
            categoryCode={filterCategory}
            categoryLabel={visibleCategoryOptions.find(o => o.value === filterCategory)?.label}
            itemLabel="清洗干预规则"
            description="删除该品类下的全部清洗干预规则，操作不可恢复。"
            getCount={getInterventionRuleCategoryCount}
            bulkDelete={bulkDeleteInterventionRules}
            onSuccess={refresh}
          />
        </Space>
        <Table dataSource={data ?? []} columns={columns} rowKey="id" size="small" loading={loading}
          pagination={{ pageSize: 20, showTotal: (t: number) => `共 ${t} 条` }} />
      </Space>

      <Modal title={editing ? '编辑干预规则' : '新增干预规则'} open={modalOpen}
        onOk={handleSave} onCancel={() => setModalOpen(false)} confirmLoading={saving}
        width={720} okText="保存" cancelText="取消">
        <Form form={form} layout="vertical" style={{ marginTop: 8 }}>
          <Form.Item label="规则名称" name="name" rules={[{ required: true, message: '请输入规则名称' }]}>
            <Input placeholder="例如：海信低价配件过滤" />
          </Form.Item>
          <Form.Item label="品类" name="category_code" rules={[{ required: true, message: '请选择品类' }]}>
            <Select showSearch placeholder="选择品类" options={visibleCategoryOptions}
              filterOption={(input, option) => (option?.label as string ?? '').toLowerCase().includes(input.toLowerCase())} />
          </Form.Item>
          <Space style={{ width: '100%' }} size={16} align="start">
            <Form.Item label="动作" name="action" rules={[{ required: true }]} style={{ width: 160 }}>
              <Select options={[{ value: 'filter', label: '过滤' }, { value: 'allow', label: '放行' }]} />
            </Form.Item>
            <Form.Item label="优先级" name="priority" rules={[{ required: true }]} style={{ width: 160 }}>
              <InputNumber min={1} max={9999} style={{ width: '100%' }} />
            </Form.Item>
          </Space>
          <Form.Item label="宝贝品牌（多个品牌用换行或逗号分隔）" name="brand_in_text">
            <Input.TextArea rows={2} placeholder="海信&#10;Vidda" />
          </Form.Item>
          <Form.Item label="商品店铺名称（多个店铺用换行或逗号分隔，命中即剔除）" name="shop_name_in_text">
            <Input.TextArea rows={2} placeholder="xxx官方旗舰店&#10;xxx专营店" />
          </Form.Item>
          <Form.Item label="商品名称包含任一关键词" name="item_name_contains_text">
            <Input.TextArea rows={2} placeholder="激光电视&#10;投影" />
          </Form.Item>
          <Form.Item label="商品名称不包含任一关键词" name="item_name_not_contains_text">
            <Input.TextArea rows={2} placeholder="配件&#10;幕布" />
          </Form.Item>
          <Form.Item
            label="类目名称包含任一关键词"
            name="category_name_contains_text"
            extra="按原始数据 Lv0-Lv5 类目名称匹配；动作为「过滤」时排除命中类目，动作为「放行」时保留命中类目。"
          >
            <Input.TextArea rows={2} placeholder="女装&#10;手机配件" />
          </Form.Item>
          <SalesQuantityConditionFields />
          <Form.Item label="启用参考价格条件" name="price_enabled" valuePropName="checked">
            <Switch />
          </Form.Item>
          <Form.Item noStyle shouldUpdate={(prev, cur) => prev.price_enabled !== cur.price_enabled || prev.price_op !== cur.price_op}>
            {({ getFieldValue }) => getFieldValue('price_enabled') ? (
              <Space size={12} align="start">
                <Form.Item label="价格关系" name="price_op" rules={[{ required: true }]} style={{ width: 140 }}>
                  <Select options={[
                    { value: 'gt', label: '大于' },
                    { value: 'gte', label: '大于等于' },
                    { value: 'lt', label: '小于' },
                    { value: 'lte', label: '小于等于' },
                    { value: 'between', label: '区间' },
                  ]} />
                </Form.Item>
                {getFieldValue('price_op') === 'between' ? (
                  <>
                    <Form.Item label="最低价" name="price_min" rules={[{ required: true, message: '请输入最低价' }]}>
                      <InputNumber min={0} precision={2} />
                    </Form.Item>
                    <Form.Item label="最高价" name="price_max" rules={[{ required: true, message: '请输入最高价' }]}>
                      <InputNumber min={0} precision={2} />
                    </Form.Item>
                  </>
                ) : (
                  <Form.Item label="价格" name="price_value" rules={[{ required: true, message: '请输入价格' }]}>
                    <InputNumber min={0} precision={2} />
                  </Form.Item>
                )}
              </Space>
            ) : null}
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}

// ══════════════════════════════════════════════
// Tab 2: 品牌写法库
// ══════════════════════════════════════════════
function BrandAliasTab() {
  const [aliasName, setAliasName] = useState('')
  const [brandCode, setBrandCode] = useState('')
  const [adding, setAdding] = useState(false)
  const { data, loading, refresh } = useRequest(() => listBrandAliases().then(r => r.data))

  const handleAdd = async () => {
    if (!aliasName.trim() || !brandCode.trim()) { message.warning('请填写写法和品牌码'); return }
    setAdding(true)
    try {
      await createBrandAlias({ alias_name: aliasName.trim(), brand_code: brandCode.trim() })
      message.success('添加成功')
      setAliasName(''); setBrandCode('')
      refresh()
    } finally { setAdding(false) }
  }

  const handleImport = async (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    try {
      const res = await importBrandAliases(fd)
      message.success(`导入完成：${res.data.imported} 条，跳过 ${res.data.skipped} 条`)
      refresh()
    } catch { /* handled by interceptor */ }
    return false
  }

  const columns = [
    { title: '原始写法', dataIndex: 'alias_name' },
    { title: '标准品牌码', dataIndex: 'brand_code', width: 140 },
    {
      title: '操作', width: 80,
      render: (_: unknown, row: { id: number }) => (
        <Popconfirm title="确认删除？" onConfirm={async () => { await deleteBrandAlias(row.id); refresh() }}>
          <Button size="small" danger icon={<DeleteOutlined />} />
        </Popconfirm>
      ),
    },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon message="清洗时 brand_raw 命中写法后自动替换为标准品牌码，提升后续匹配准确率。" />
      <Space wrap>
        <Input placeholder="原始写法（如：索尼）" value={aliasName} onChange={e => setAliasName(e.target.value)}
          style={{ width: 180 }} />
        <Input placeholder="标准品牌码（如：SONY）" value={brandCode} onChange={e => setBrandCode(e.target.value)}
          style={{ width: 180 }} onPressEnter={handleAdd} />
        <Button type="primary" icon={<PlusOutlined />} loading={adding} onClick={handleAdd}>添加</Button>
        <Upload beforeUpload={handleImport} showUploadList={false} accept=".xlsx,.xls">
          <Button icon={<UploadOutlined />}>Excel 批量导入</Button>
        </Upload>
      </Space>
      <Table dataSource={data ?? []} columns={columns} rowKey="id" size="small" loading={loading}
        pagination={{ pageSize: 20, showTotal: (t: number) => `共 ${t} 条` }} />
    </Space>
  )
}

// ══════════════════════════════════════════════
// Tab 3: 匹配规则
// ══════════════════════════════════════════════
function MatchRuleTab() {
  const [modalOpen, setModalOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form] = Form.useForm()
  const { data, loading, refresh } = useRequest(() => listMatchRules().then(r => r.data))
  const { data: modelsData } = useRequest(() => listModels({ page: 1, page_size: 500 }).then(r => r.data))
  const modelOptions = (modelsData?.items ?? []).map(m => ({
    value: m.id,
    label: formatModelLabel(m),
  }))

  const openCreate = () => { setEditingId(null); form.resetFields(); setModalOpen(true) }
  const openEdit = (row: { id: number; keyword: string; match_type: string; model_id: number; priority: number }) => {
    setEditingId(row.id)
    form.setFieldsValue({ keyword: row.keyword, match_type: row.match_type, model_id: row.model_id, priority: row.priority })
    setModalOpen(true)
  }

  const handleSubmit = async () => {
    const vals = await form.validateFields()
    if (editingId) {
      await updateMatchRule(editingId, vals)
      message.success('更新成功')
    } else {
      await createMatchRule(vals)
      message.success('添加成功')
    }
    setModalOpen(false)
    refresh()
  }

  const columns = [
    { title: '优先级', dataIndex: 'priority', width: 80, sorter: (a: { priority: number }, b: { priority: number }) => a.priority - b.priority },
    { title: '关键词', dataIndex: 'keyword', ellipsis: true },
    { title: '匹配方式', dataIndex: 'match_type', width: 100,
      render: (v: string) => <Tag color={v === 'exact' ? 'blue' : 'cyan'}>{v === 'exact' ? '精准' : '包含'}</Tag> },
    { title: '品牌码', dataIndex: 'brand_code', width: 100 },
    { title: '型号码', dataIndex: 'model_code', width: 120, render: (v: string | null) => v || '-' },
    { title: '状态', dataIndex: 'is_active', width: 80,
      render: (v: number) => v ? <Tag color="green">启用</Tag> : <Tag color="default">禁用</Tag> },
    {
      title: '操作', width: 130,
      render: (_: unknown, row: { id: number; keyword: string; match_type: string; model_id: number; priority: number; is_active: number }) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEdit(row)}>编辑</Button>
          <Button size="small" onClick={async () => {
            await updateMatchRule(row.id, { is_active: row.is_active ? 0 : 1 }); refresh()
          }}>{row.is_active ? '禁用' : '启用'}</Button>
          <Popconfirm title="确认删除？" onConfirm={async () => { await deleteMatchRule(row.id); refresh() }}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <>
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Alert type="info" showIcon
          message="S0.5 层：优先级数字越小越先执行。命中后直接出结果，跳过 S1-S4 算法。建议关键词长度 ≥ 5 字符（使用「精准」模式除外）。" />
        <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新增规则</Button>
        <Table dataSource={data ?? []} columns={columns} rowKey="id" size="small" loading={loading}
          pagination={{ pageSize: 20, showTotal: (t: number) => `共 ${t} 条` }} />
      </Space>

      <Modal title={editingId ? '编辑规则' : '新增规则'} open={modalOpen}
        onOk={handleSubmit} onCancel={() => setModalOpen(false)} okText="保存" cancelText="取消">
        <Form form={form} layout="vertical" style={{ marginTop: 8 }}>
          <Form.Item label="关键词" name="keyword" rules={[{ required: true, message: '请输入关键词' }]}>
            <Input placeholder="在商品名称中匹配的关键词" />
          </Form.Item>
          <Form.Item label="匹配方式" name="match_type" initialValue="contains">
            <Select options={[{ value: 'contains', label: '包含（商品名称包含该词）' }, { value: 'exact', label: '精准（商品名称完全等于该词）' }]} />
          </Form.Item>
          <Form.Item label="目标型号" name="model_id" rules={[{ required: true, message: '请选择型号' }]}>
            <Select showSearch placeholder="搜索品牌/型号码" options={modelOptions}
              filterOption={(input, option) =>
                (option?.label as string ?? '').toLowerCase().includes(input.toLowerCase())} />
          </Form.Item>
          <Form.Item label="优先级" name="priority" initialValue={100}>
            <InputNumber min={1} max={9999} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}

// ══════════════════════════════════════════════
// Tab 4: 干扰项存档
// ══════════════════════════════════════════════
function FilteredItemTab() {
  const [searchParams] = useSearchParams()
  const initialJobId = searchParams.get('job_id') ? Number(searchParams.get('job_id')) : undefined
  const [jobId, setJobId] = useState<number | undefined>(initialJobId)
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const [selectedIds, setSelectedIds] = useState<number[]>([])

  const { data: jobsData } = useRequest(() => listCleanJobs().then(r => r.data))
  const { data, loading, refresh } = useRequest(
    () => listFilteredItems({ clean_job_id: jobId, keyword: keyword || undefined, page, page_size: 20 }).then(r => r.data),
    { refreshDeps: [jobId, keyword, page] }
  )

  const handleRecover = async (id: number) => {
    await recoverFilteredItem(id)
    message.success('已恢复到原任务并完成匹配，可前往任务复核队列查看')
    refresh()
  }

  const handleBatchRecover = async () => {
    if (!selectedIds.length) { message.warning('请先勾选数据'); return }
    const result = await recoverFilteredItemsBatch(selectedIds)
    message.success(`已恢复 ${result.data.recovered} 条并完成匹配，可前往原任务复核队列查看`)
    setSelectedIds([])
    refresh()
  }

  const columns = [
    { title: '商品名称', dataIndex: 'item_name', ellipsis: true },
    { title: '原始品牌', dataIndex: 'brand_raw', width: 120 },
    { title: '命中规则', dataIndex: 'intervention_rule_name', width: 160,
      render: (v: string | null, row: { matched_keyword?: string | null }) => v || row.matched_keyword || '-' },
    { title: '命中原因', dataIndex: 'matched_reason', ellipsis: true,
      render: (v: string | null) => v || '-' },
    { title: '清洗任务', dataIndex: 'clean_job_id', width: 90 },
    {
      title: '操作', width: 80,
      render: (_: unknown, row: { id: number; matched_keyword?: string | null }) => (
        <Button size="small" type="link" onClick={() => handleRecover(row.id)}>恢复</Button>
      ),
    },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="warning" showIcon message="恢复后数据将重新进入清洗数据集，可在匹配页对其执行型号匹配。" />
      <Space wrap>
        <Select allowClear placeholder="筛选清洗任务" style={{ width: 200 }}
          value={jobId} onChange={(v: number | undefined) => { setJobId(v); setPage(1) }}
          options={(jobsData ?? []).map((j: { id: number; created_at: string }) => ({
            value: j.id, label: `任务 #${j.id}（${j.created_at?.slice(0, 10) || '-'}）`
          }))} />
        <Input.Search placeholder="搜索命中规则" allowClear style={{ width: 200 }}
          onSearch={(v: string) => { setKeyword(v); setPage(1) }} />
        <Button onClick={handleBatchRecover} disabled={!selectedIds.length}>
          批量恢复（{selectedIds.length}）
        </Button>
      </Space>
      <Table
        dataSource={data?.items ?? []} columns={columns} rowKey="id" size="small" loading={loading}
        rowSelection={{ selectedRowKeys: selectedIds, onChange: (keys: React.Key[]) => setSelectedIds(keys as number[]) }}
        pagination={{ current: page, total: data?.total ?? 0, pageSize: 20,
          onChange: setPage, showTotal: (t: number) => `共 ${t} 条` }}
      />
    </Space>
  )
}

// ══════════════════════════════════════════════
// Tab 5: 属性规则
// ══════════════════════════════════════════════
function AttrRuleTab() {
  const [modalOpen, setModalOpen] = useState(false)
  const [attrImportOpen, setAttrImportOpen] = useState(false)
  const [editing, setEditing] = useState<Record<string, unknown> | null>(null)
  const [filterCategory, setFilterCategory] = useState<string | undefined>(undefined)
  const [form] = Form.useForm()

  const currentUser = readStoredUser()
  const { data: categories } = useRequest(() =>
    listAttrRuleCategories().then(r => r.data as { code: string; name: string }[])
  )
  const { data, loading, refresh } = useRequest(
    () => listAttrRules(filterCategory ? { category_code: filterCategory } : undefined).then(r => r.data),
    { refreshDeps: [filterCategory] }
  )

  const openAdd = () => { setEditing(null); form.resetFields(); setModalOpen(true) }
  const openEdit = (row: Record<string, unknown>) => {
    setEditing(row)
    form.setFieldsValue({ ...row, category_code: row.category_code ?? undefined })
    setModalOpen(true)
  }

  const handleSave = async () => {
    const values = await form.validateFields()
    values.category_code = values.category_code || null
    if (editing) {
      await updateAttrRule(editing.id as number, values)
      message.success('更新成功')
    } else {
      await createAttrRule(values)
      message.success('添加成功')
    }
    setModalOpen(false)
    refresh()
  }

  const visibleCategories = useMemo(() => {
    if (!currentUser) return categories ?? []
    if (currentUser.is_admin === 1) return categories ?? []
    if (!currentUser.category_permissions?.length) return categories ?? []
    const allowed = new Set(currentUser.category_permissions)
    return (categories ?? []).filter(c => allowed.has(c.code))
  }, [categories, currentUser])
  const categoryOptions = [
    { value: '', label: '全部' },
    { value: '__global__', label: '全局（无品类限制）' },
    ...visibleCategories.map(c => ({ value: c.code, label: c.name })),
  ]

  const columns = [
    { title: '品类', dataIndex: 'category_code', width: 120,
      render: (v: string | null) => {
        if (!v) return <Tag color="blue">全局</Tag>
        const cat = (categories ?? []).find(c => c.code === v)
        return <Tag>{cat ? cat.name : v}</Tag>
      } },
    { title: '关键词', dataIndex: 'keyword', ellipsis: true },
    { title: '匹配方式', dataIndex: 'match_type', width: 90,
      render: (v: string) => v === 'exact' ? '精准' : '包含' },
    { title: '属性名', dataIndex: 'attr_name', width: 120 },
    { title: '属性值', dataIndex: 'attr_value', ellipsis: true },
    { title: '优先级', dataIndex: 'priority', width: 80 },
    { title: '状态', dataIndex: 'is_active', width: 80,
      render: (v: number) => v ? <Tag color="green">启用</Tag> : <Tag color="default">禁用</Tag> },
    {
      title: '操作', width: 150,
      render: (_: unknown, row: Record<string, unknown>) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEdit(row)}>编辑</Button>
          <Button size="small" icon={row.is_active ? <StopOutlined /> : <CheckCircleOutlined />}
            onClick={async () => { await updateAttrRule(row.id as number, { is_active: row.is_active ? 0 : 1 }); refresh() }}>
            {row.is_active ? '禁用' : '启用'}
          </Button>
          <Popconfirm title="确认删除？" onConfirm={async () => { await deleteAttrRule(row.id as number); refresh() }}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  const modalCategoryOptions = [
    { value: '', label: '全局（不限品类）' },
    ...(categories ?? []).map(c => ({ value: c.code, label: c.name })),
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon
        message="属性规则在型号确认后自动触发，根据商品名称中的关键词自动打属性标签（如屏幕尺寸、声道数等）。品类规则优先于全局规则。" />
      <Space wrap>
        <Select
          placeholder="按品类筛选"
          allowClear
          style={{ width: 160 }}
          options={categoryOptions}
          value={filterCategory}
          onChange={v => setFilterCategory(v || undefined)}
        />
        <Button type="primary" icon={<PlusOutlined />} onClick={openAdd}>添加规则</Button>
        <Button icon={<UploadOutlined />} onClick={() => setAttrImportOpen(true)}>批量导入</Button>
        <BulkDeleteByCategory
          categoryCode={filterCategory && filterCategory !== '__global__' ? filterCategory : undefined}
          categoryLabel={categoryOptions.find(o => o.value === filterCategory)?.label}
          itemLabel="属性规则"
          description="删除该品类下的全部属性规则（全局规则不受影响），操作不可恢复。"
          getCount={getAttrRuleCategoryCount}
          bulkDelete={bulkDeleteAttrRules}
          onSuccess={refresh}
        />
      </Space>
      <Table dataSource={data ?? []} columns={columns} rowKey="id" size="small" loading={loading}
        pagination={{ pageSize: 20, showTotal: (t: number) => `共 ${t} 条` }} />

      <ImportMappingModal
        open={attrImportOpen}
        module="attr"
        standardFields={[
          { value: 'keyword', label: '关键词', required: true },
          { value: 'match_type', label: '匹配方式' },
          { value: 'attr_name', label: '属性名', required: true },
          { value: 'attr_value', label: '属性值', required: true },
          { value: 'priority', label: '优先级' },
        ]}
        headersUrl="/rules/attr-rules/headers"
        confirmUrl="/rules/attr-rules/confirm"
        onSuccess={() => { refresh() }}
        onClose={() => setAttrImportOpen(false)}
      />

      <Modal
        title={editing ? '编辑属性规则' : '新增属性规则'}
        open={modalOpen}
        onOk={handleSave}
        onCancel={() => setModalOpen(false)}
        destroyOnClose
      >
        <Form form={form} layout="vertical">
          <Form.Item label="品类（留空=全局生效）" name="category_code">
            <Select allowClear placeholder="选择品类（不选=全局）" options={modalCategoryOptions} />
          </Form.Item>
          <Form.Item label="关键词" name="keyword" rules={[{ required: true, message: '请输入关键词' }]}>
            <Input placeholder="如：65英寸" />
          </Form.Item>
          <Form.Item label="匹配方式" name="match_type" initialValue="contains">
            <Select options={[{ value: 'contains', label: '包含' }, { value: 'exact', label: '精准' }]} />
          </Form.Item>
          <Form.Item label="属性名" name="attr_name" rules={[{ required: true, message: '请输入属性名' }]}>
            <Input placeholder="如：屏幕尺寸" />
          </Form.Item>
          <Form.Item label="属性值" name="attr_value" rules={[{ required: true, message: '请输入属性值' }]}>
            <Input placeholder="如：65英寸" />
          </Form.Item>
          <Form.Item label="优先级（数字越小越先执行）" name="priority" initialValue={100}>
            <InputNumber min={1} max={9999} style={{ width: '100%' }} />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}

// ══════════════════════════════════════════════
// Tab 6: 修正规则
// ══════════════════════════════════════════════
interface CorrectionRule {
  id: number
  name: string
  category_code: string | null
  brand_code: string | null
  model_id: number | null
  attr_name: string | null
  attr_value: string | null
  target: string
  rule_type: string
  value: number
  priority: number
  is_active: boolean
}

function CorrectionRulesTab() {
  const [modalOpen, setModalOpen] = useState(false)
  const [editingId, setEditingId] = useState<number | null>(null)
  const [form] = Form.useForm()
  const [filterCategory, setFilterCategory] = useState<string | undefined>()
  const currentUser = readStoredUser()
  const { options: categoryOptions } = useCategoryOptions()
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter(c => allowed.has(c.value))
  }, [categoryOptions, currentUser])
  const { data, loading, refresh } = useRequest(
    () => listCorrectionRules(filterCategory ? { category_code: filterCategory } : undefined).then(r => r.data),
    { refreshDeps: [filterCategory] }
  )

  const openCreate = () => {
    setEditingId(null)
    form.resetFields()
    form.setFieldsValue({ priority: 100, is_active: true })
    setModalOpen(true)
  }

  const openEdit = (row: CorrectionRule) => {
    setEditingId(row.id)
    form.setFieldsValue({
      name: row.name,
      category_code: row.category_code ?? undefined,
      brand_code: row.brand_code ?? undefined,
      model_id: row.model_id ?? undefined,
      attr_name: row.attr_name ?? undefined,
      attr_value: row.attr_value ?? undefined,
      target: row.target,
      rule_type: row.rule_type,
      value: row.value,
      priority: row.priority,
      is_active: row.is_active,
    })
    setModalOpen(true)
  }

  const handleSubmit = async () => {
    const vals = await form.validateFields()
    // convert empty strings to null for optional fields
    const payload: Record<string, unknown> = {
      ...vals,
      category_code: vals.category_code || null,
      brand_code: vals.brand_code || null,
      model_id: vals.model_id ?? null,
      attr_name: vals.attr_name || null,
      attr_value: vals.attr_value || null,
    }
    if (editingId) {
      await updateCorrectionRule(editingId, payload)
      message.success('更新成功')
    } else {
      await createCorrectionRule(payload)
      message.success('添加成功')
    }
    setModalOpen(false)
    refresh()
  }

  const targetLabel = (v: string) =>
    ({ sales_qty: '销量', sales_amount: '销售额', both: '销量+销售额' }[v] ?? v)

  const ruleTypeLabel = (v: string) =>
    ({ multiply: '乘系数', offset: '加偏移' }[v] ?? v)

  const columns = [
    { title: '名称', dataIndex: 'name', ellipsis: true },
    { title: '品类', dataIndex: 'category_code', width: 100,
      render: (v: string | null) => v ? <Tag>{v}</Tag> : <Tag color="blue">全局</Tag> },
    { title: '品牌', dataIndex: 'brand_code', width: 100,
      render: (v: string | null) => v ?? '—' },
    { title: '型号ID', dataIndex: 'model_id', width: 80,
      render: (v: number | null) => v ?? '—' },
    { title: '属性(name=value)', width: 160,
      render: (_: unknown, row: CorrectionRule) =>
        row.attr_name ? `${row.attr_name}=${row.attr_value ?? ''}` : '—' },
    { title: '目标', dataIndex: 'target', width: 110,
      render: (v: string) => targetLabel(v) },
    { title: '类型', dataIndex: 'rule_type', width: 90,
      render: (v: string) => ruleTypeLabel(v) },
    { title: '值', dataIndex: 'value', width: 80 },
    { title: '优先级', dataIndex: 'priority', width: 80,
      sorter: (a: CorrectionRule, b: CorrectionRule) => a.priority - b.priority },
    { title: '启用', dataIndex: 'is_active', width: 70,
      render: (v: boolean) => v ? <Tag color="green">启用</Tag> : <Tag color="default">禁用</Tag> },
    {
      title: '操作', width: 120,
      render: (_: unknown, row: CorrectionRule) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEdit(row)}>编辑</Button>
          <Popconfirm title="确认删除？" onConfirm={async () => { await deleteCorrectionRule(row.id); refresh() }}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ),
    },
  ]

  return (
    <>
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Alert type="info" showIcon
          message="修正规则在发布前对匹配结果的销量/销售额执行系数乘法或偏移量加减。优先级数字越小越先执行，可按品类/品牌/型号/属性组合精细匹配。" />
        <Space wrap>
          <Select
            placeholder="品类筛选"
            allowClear
            style={{ width: 140 }}
            options={visibleCategoryOptions}
            value={filterCategory}
            onChange={v => setFilterCategory(v || undefined)}
          />
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新增规则</Button>
          <BulkDeleteByCategory
            categoryCode={filterCategory}
            categoryLabel={visibleCategoryOptions.find(o => o.value === filterCategory)?.label}
            itemLabel="修正规则"
            description="删除该品类下的全部修正规则，操作不可恢复。"
            getCount={getCorrectionRuleCategoryCount}
            bulkDelete={bulkDeleteCorrectionRules}
            onSuccess={refresh}
          />
        </Space>
        <Table
          dataSource={data ?? []}
          columns={columns}
          rowKey="id"
          size="small"
          loading={loading}
          pagination={{ pageSize: 20, showTotal: (t: number) => `共 ${t} 条` }}
        />
      </Space>

      <Modal
        title={editingId ? '编辑修正规则' : '新增修正规则'}
        open={modalOpen}
        onOk={handleSubmit}
        onCancel={() => setModalOpen(false)}
        okText="保存"
        cancelText="取消"
        destroyOnClose
      >
        <Form form={form} layout="vertical" style={{ marginTop: 8 }}>
          <Form.Item label="名称" name="name" rules={[{ required: true, message: '请输入规则名称' }]}>
            <Input placeholder="规则名称，便于识别" />
          </Form.Item>
          <Form.Item label="品类（留空=全局）" name="category_code">
            <Select
              allowClear
              placeholder="选择品类（留空=全局）"
              options={visibleCategoryOptions}
            />
          </Form.Item>
          <Form.Item label="品牌码（留空=不限）" name="brand_code">
            <Input placeholder="如：SONY" />
          </Form.Item>
          <Form.Item label="型号ID（留空=不限）" name="model_id">
            <InputNumber min={1} style={{ width: '100%' }} placeholder="精确匹配某个型号ID" />
          </Form.Item>
          <Form.Item label="属性名（留空=不限）" name="attr_name">
            <Input placeholder="如：屏幕尺寸" />
          </Form.Item>
          <Form.Item label="属性值（留空=不限）" name="attr_value">
            <Input placeholder="如：65英寸" />
          </Form.Item>
          <Form.Item label="目标字段" name="target" initialValue="both" rules={[{ required: true }]}>
            <Select options={[
              { value: 'sales_qty', label: '销量' },
              { value: 'sales_amount', label: '销售额' },
              { value: 'both', label: '销量 + 销售额' },
            ]} />
          </Form.Item>
          <Form.Item label="规则类型" name="rule_type" initialValue="multiply" rules={[{ required: true }]}>
            <Select options={[
              { value: 'multiply', label: '乘系数（value × 系数）' },
              { value: 'offset', label: '加偏移（value + 偏移量）' },
            ]} />
          </Form.Item>
          <Form.Item label="值（系数或偏移量）" name="value" rules={[{ required: true, message: '请输入数值' }]}>
            <InputNumber style={{ width: '100%' }} placeholder="如：0.9 或 -100" step={0.01} />
          </Form.Item>
          <Form.Item label="优先级（数字越小越先执行）" name="priority" initialValue={100}>
            <InputNumber min={1} max={9999} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="启用" name="is_active" valuePropName="checked" initialValue={true}>
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </>
  )
}

// ══════════════════════════════════════════════
// 干扰链接库（按品类生效）
// ══════════════════════════════════════════════
function InterferenceLinkTab() {
  const [keyword, setKeyword] = useState('')
  const [createdBy, setCreatedBy] = useState('')
  const [importedAt, setImportedAt] = useState('')
  const [selectedRows, setSelectedRows] = useState<InterferenceLinkItem[]>([])
  const [deleteRows, setDeleteRows] = useState<InterferenceLinkItem[] | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [filterCategory, setFilterCategory] = useState<string | undefined>()
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const currentUser = readStoredUser()
  const { options: categoryOptions } = useCategoryOptions()
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter(c => allowed.has(c.value))
  }, [categoryOptions, currentUser])
  const { data, loading, refresh } = useRequest(
    () => listInterferenceLinks({
      keyword: keyword || undefined,
      category_code: filterCategory || undefined,
      created_by: createdBy.trim() || undefined,
      imported_at: importedAt || undefined,
      page,
      page_size: pageSize,
    }).then(r => r.data),
    { refreshDeps: [keyword, filterCategory, createdBy, importedAt, page, pageSize] }
  )
  useEffect(() => { setSelectedRows([]) }, [keyword, filterCategory, createdBy, importedAt])

  const refreshAfterDelete = () => {
    setSelectedRows([])
    setPage(1)
    refresh()
  }

  const handleDeleteSelected = async () => {
    if (!deleteRows || deleting) return
    setDeleting(true)
    try {
      const ids = snapshotInterferenceSelection(deleteRows.map(row => row.id))
      const res = await deleteSelectedInterferenceLinks(ids)
      message.success(`已删除 ${res.data.deleted} 条干扰链接`)
      setDeleteRows(null)
      refreshAfterDelete()
    } catch { /* handled by interceptor; 保留弹窗以便查看失败范围 */ }
    finally { setDeleting(false) }
  }

  const triggerDownload = (blob: Blob, filename: string) => {
    const url = window.URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = filename
    document.body.appendChild(link)
    link.click()
    document.body.removeChild(link)
    window.URL.revokeObjectURL(url)
  }

  const handleDownloadTemplate = async () => {
    try {
      const res = await downloadInterferenceLinkTemplate()
      triggerDownload(res.data, '干扰链接库导入模板.xlsx')
    } catch { /* handled by interceptor */ }
  }

  const handleImport = async (file: File) => {
    const fd = new FormData()
    fd.append('file', file)
    try {
      const res = await importInterferenceLinks(fd)
      message.success(`导入完成：新增 ${res.data.imported} 条，跳过 ${res.data.skipped} 条`)
      setSelectedRows([])
      setPage(1)
      refresh()
    } catch { /* handled by interceptor */ }
    return false
  }

  const columns = [
    { title: 'ID', dataIndex: 'id', width: 70 },
    { title: '链接', dataIndex: 'url', ellipsis: true, render: (v: string) => <Text code style={{ wordBreak: 'break-all' }}>{v}</Text> },
    {
      title: '品类', dataIndex: 'category_code', width: 140,
      render: (_: string | null, row: { category_code?: string | null; category_name?: string | null }) =>
        row.category_name ? `${row.category_name}（${row.category_code}）` : (row.category_code || '-'),
    },
    { title: '备注', dataIndex: 'remark', width: 160, render: (v: string | null) => v || '-' },
    { title: '操作人', dataIndex: 'created_by', width: 100, render: (v: string | null) => v || '-' },
    { title: '导入时间', dataIndex: 'created_at', width: 160, render: (v: string) => (v || '').slice(0, 19).replace('T', ' ') },
    {
      title: '操作', width: 90,
      render: (_: unknown, row: { id: number }) => (
        <Popconfirm title="确认删除该链接？" onConfirm={async () => { await deleteInterferenceLink(row.id); refreshAfterDelete() }}>
          <Button size="small" danger aria-label="删除该链接" icon={<DeleteOutlined />} />
        </Popconfirm>
      ),
    },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert type="info" showIcon message="干扰链接库按品类生效（品类必填）：清洗时只应用当前品类的链接，商品链接命中（包含匹配，大小写不敏感）即直接剔除，进入干扰项存档。" />
      <Space wrap>
        <Button type="primary" icon={<UploadOutlined />} onClick={handleDownloadTemplate}>下载模板</Button>
        <Upload beforeUpload={handleImport} showUploadList={false} accept=".xlsx,.xls,.csv">
          <Button icon={<UploadOutlined />}>Excel 批量导入</Button>
        </Upload>
        <Select
          placeholder="品类筛选"
          allowClear
          style={{ width: 200 }}
          options={visibleCategoryOptions}
          value={filterCategory}
          onChange={v => { setFilterCategory(v); setPage(1) }}
        />
        <Input placeholder="搜索链接" allowClear value={keyword} onChange={e => { setKeyword(e.target.value); setPage(1) }}
          style={{ width: 220 }} />
        <Input placeholder="导入账号（精确匹配）" allowClear value={createdBy}
          onChange={e => { setCreatedBy(e.target.value); setPage(1) }} style={{ width: 200 }} />
        <Input.Search placeholder="导入时间：2026-11-30 14:39:07" allowClear
          aria-label="导入时间（北京时间）" style={{ width: 320 }} enterButton="筛选时间"
          onSearch={value => {
            const time = value.trim()
            if (!validInterferenceImportTime(time)) { message.error('请输入有效的北京时间 YYYY-MM-DD HH:mm:ss'); return }
            setImportedAt(time); setPage(1)
          }} />
        <Button danger icon={<DeleteOutlined />} disabled={!selectedRows.length || selectedRows.length > 2000 || loading}
          onClick={() => setDeleteRows(selectedRows.map(row => ({ ...row })))}>
          删除所选（{selectedRows.length}）
        </Button>
        <Button disabled={!selectedRows.length} onClick={() => setSelectedRows([])}>清空勾选</Button>
        <BulkDeleteByCategory
          categoryCode={filterCategory}
          categoryLabel={visibleCategoryOptions.find(o => o.value === filterCategory)?.label}
          itemLabel="干扰链接"
          description="此入口删除该品类下的全部干扰链接，不受链接、账号或导入时间筛选影响。仅删除勾选记录请使用「删除所选」。操作不可恢复。"
          getCount={getInterferenceLinkCategoryCount}
          bulkDelete={bulkDeleteInterferenceLinks}
          onSuccess={refreshAfterDelete}
        />
      </Space>
      <Text type="secondary">勾选支持跨页保留，每次最多删除 2000 条；修改筛选会清空勾选。导入时间按北京时间精确到秒，输入后点击「筛选时间」。</Text>
      <Table
        dataSource={data?.items ?? []}
        columns={columns}
        rowKey="id"
        rowSelection={{
          selectedRowKeys: selectedRows.map(row => row.id),
          preserveSelectedRowKeys: true,
          onChange: (_keys, rows) => setSelectedRows(rows),
        }}
        size="small"
        loading={loading}
        scroll={{ x: 'max-content' }}
        pagination={{
          current: page,
          pageSize,
          total: data?.total ?? 0,
          showSizeChanger: true,
          pageSizeOptions: [20, 50, 100, 200, 500],
          showTotal: (t: number) => `共 ${t} 条`,
          onChange: (p, ps) => { setPage(p); setPageSize(ps) },
        }}
      />
      <Modal title="批量删除所选干扰链接" open={deleteRows !== null}
        onCancel={() => { if (!deleting) setDeleteRows(null) }}
        onOk={handleDeleteSelected} okText="确认删除所选" cancelText="取消"
        confirmLoading={deleting} cancelButtonProps={{ disabled: deleting }}
        closable={!deleting} maskClosable={!deleting}
        okButtonProps={{ danger: true, disabled: !deleteRows?.length || deleting }} width={850}>
        <Alert type="warning" showIcon message={`仅删除下方 ${deleteRows?.length ?? 0} 条已勾选链接，操作不可恢复。`}
          description="请核对品类、链接、导入账号和时间。已有的清洗结果和干扰项存档不会自动恢复；删除的链接最多约 5 分钟后停止参与新任务的清洗。" />
        <Table size="small" rowKey="id" dataSource={deleteRows ?? []} pagination={false}
          scroll={{ y: 300, x: 'max-content' }} columns={columns.filter(column => column.title !== '操作')} />
      </Modal>
    </Space>
  )
}

// ══════════════════════════════════════════════
// Tab 7: 白牌/公模归类
// ══════════════════════════════════════════════
const WHITE_LABEL_MODES = [
  { value: 'off', label: '关闭' },
  { value: 'suggest', label: '半自动（只给候选）' },
  { value: 'auto', label: '全自动（直接归类）' },
]

function whiteLabelModelLabel(model?: WhiteLabelModel | null) {
  if (!model) return '-'
  return `${model.brand_code || '-'} ${model.model_name || model.model_code || ''}`.trim()
}

function WhiteLabelTab() {
  const [selectedCategory, setSelectedCategory] = useState<string | undefined>()
  const [policyForm] = Form.useForm()
  const [ruleForm] = Form.useForm()
  const [ruleModalOpen, setRuleModalOpen] = useState(false)
  const [editingRule, setEditingRule] = useState<WhiteLabelRule | null>(null)
  const [savingPolicy, setSavingPolicy] = useState(false)

  const { data: policies, refresh: refreshPolicies } = useRequest(
    () => listWhiteLabelPolicies().then(r => r.data)
  )
  const { data: models } = useRequest(
    () => selectedCategory ? listWhiteLabelModels(selectedCategory).then(r => r.data) : Promise.resolve([]),
    { refreshDeps: [selectedCategory] }
  )
  const { data: rules, loading: rulesLoading, refresh: refreshRules } = useRequest(
    () => selectedCategory ? listWhiteLabelRules(selectedCategory).then(r => r.data) : Promise.resolve([]),
    { refreshDeps: [selectedCategory] }
  )

  const currentPolicy = useMemo(
    () => (policies ?? []).find(p => p.category_code === selectedCategory),
    [policies, selectedCategory],
  )

  useEffect(() => {
    if (!currentPolicy) {
      policyForm.resetFields()
      return
    }
    policyForm.setFieldsValue({
      enabled: currentPolicy.enabled,
      mode: currentPolicy.mode,
      brand_code: currentPolicy.brand_code,
      unmatched_model_id: currentPolicy.unmatched_model_id,
    })
  }, [currentPolicy, policyForm])

  const handleSavePolicy = async () => {
    if (!selectedCategory) return
    const values = await policyForm.validateFields()
    setSavingPolicy(true)
    try {
      await upsertWhiteLabelPolicy(selectedCategory, {
        enabled: !!values.enabled,
        mode: values.mode,
        brand_code: values.brand_code,
        unmatched_model_id: values.unmatched_model_id ?? null,
      })
      message.success('白牌策略已保存')
      refreshPolicies()
    } finally {
      setSavingPolicy(false)
    }
  }

  const openAddRule = () => {
    setEditingRule(null)
    ruleForm.resetFields()
    ruleForm.setFieldsValue({ match_type: 'contains', priority: 100, is_active: true })
    setRuleModalOpen(true)
  }

  const openEditRule = (rule: WhiteLabelRule) => {
    setEditingRule(rule)
    ruleForm.setFieldsValue({
      keyword: rule.keyword,
      match_type: rule.match_type,
      model_id: rule.model_id,
      priority: rule.priority,
      is_active: rule.is_active,
    })
    setRuleModalOpen(true)
  }

  const handleSaveRule = async () => {
    if (!selectedCategory) return
    const values = await ruleForm.validateFields()
    if (editingRule) {
      await updateWhiteLabelRule(editingRule.id, values)
      message.success('规则已更新')
    } else {
      await createWhiteLabelRule({
        category_code: selectedCategory,
        keyword: values.keyword,
        match_type: values.match_type,
        model_id: values.model_id,
        priority: values.priority,
        is_active: !!values.is_active,
      })
      message.success('规则已新增')
    }
    setRuleModalOpen(false)
    refreshRules()
  }

  const modelOptions = (models ?? []).map(m => ({
    value: m.id,
    label: whiteLabelModelLabel(m),
  }))

  const ruleColumns = [
    { title: '关键词', dataIndex: 'keyword', ellipsis: true },
    { title: '匹配方式', dataIndex: 'match_type', width: 90,
      render: (v: string) => v === 'exact' ? '精准' : '包含' },
    { title: '占位型号（类型）', width: 200,
      render: (_: unknown, row: WhiteLabelRule) => whiteLabelModelLabel({
        id: row.model_id,
        brand_code: row.brand_code ?? '',
        model_code: row.model_code,
        model_name: row.model_name,
      }) },
    { title: '优先级', dataIndex: 'priority', width: 80 },
    { title: '状态', dataIndex: 'is_active', width: 80,
      render: (v: boolean) => v ? <Tag color="green">启用</Tag> : <Tag>禁用</Tag> },
    { title: '操作', width: 180,
      render: (_: unknown, row: WhiteLabelRule) => (
        <Space size={4}>
          <Button size="small" onClick={() => openEditRule(row)}>编辑</Button>
          <Button size="small" onClick={async () => {
            await updateWhiteLabelRule(row.id, { is_active: !row.is_active })
            refreshRules()
          }}>{row.is_active ? '禁用' : '启用'}</Button>
          <Popconfirm title="确认删除？" onConfirm={async () => {
            await deleteWhiteLabelRule(row.id)
            refreshRules()
          }}>
            <Button size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      ) },
  ]

  return (
    <Space direction="vertical" size={12} style={{ width: '100%' }}>
      <Alert
        type="info"
        showIcon
        message="白牌/公模归类只在前面的品牌、型号都匹配不到时生效。占位型号不会参与普通自动匹配，也不会作为 URL/历史库的品牌证据。关闭时完全不影响现有流程。"
      />
      <Space wrap>
        <Text strong>品类</Text>
        <Select
          style={{ width: 260 }}
          placeholder="选择品类"
          value={selectedCategory}
          onChange={setSelectedCategory}
          options={(policies ?? []).map(p => ({
            value: p.category_code,
            label: `${p.category_name}（${p.category_code}）`,
          }))}
        />
        {currentPolicy && (
          <Tag color={currentPolicy.enabled ? 'green' : 'default'}>
            {currentPolicy.enabled ? '已启用' : '未启用'}
          </Tag>
        )}
      </Space>

      {!selectedCategory && <Text type="secondary">请先选择品类，再配置白牌策略和归类规则。</Text>}

      {selectedCategory && (
        <Card size="small" title="品类开关">
          <Form form={policyForm} layout="inline" style={{ rowGap: 12 }}>
            <Form.Item label="启用白牌归类" name="enabled" valuePropName="checked">
              <Switch />
            </Form.Item>
            <Form.Item label="模式" name="mode">
              <Select style={{ width: 200 }} options={WHITE_LABEL_MODES} />
            </Form.Item>
            <Form.Item label="占位品牌" name="brand_code">
              <Select style={{ width: 140 }} options={[
                { value: '无品牌', label: '无品牌' },
                { value: '其他品牌', label: '其他品牌' },
              ]} />
            </Form.Item>
            <Form.Item label="未命中兜底型号" name="unmatched_model_id">
              <Select style={{ width: 220 }} allowClear placeholder="可不选" options={modelOptions} />
            </Form.Item>
            <Form.Item>
              <Button type="primary" loading={savingPolicy} onClick={handleSavePolicy}>保存策略</Button>
            </Form.Item>
          </Form>
          <Text type="secondary">
            关闭：不自动归类；半自动：命中后只写候选，仍走人工确认；全自动：命中后直接归类并可发布。
          </Text>
        </Card>
      )}

      {selectedCategory && (
        <Card
          size="small"
          title="归类规则（关键词 → 类型）"
          extra={<Button type="primary" icon={<PlusOutlined />} onClick={openAddRule}>添加规则</Button>}
        >
          <Table
            dataSource={rules ?? []}
            columns={ruleColumns}
            rowKey="id"
            size="small"
            loading={rulesLoading}
            pagination={{ pageSize: 20, showTotal: (t: number) => `共 ${t} 条` }}
          />
        </Card>
      )}

      <Modal
        title={editingRule ? '编辑白牌规则' : '新增白牌规则'}
        open={ruleModalOpen}
        onOk={handleSaveRule}
        onCancel={() => setRuleModalOpen(false)}
        destroyOnClose
      >
        <Form form={ruleForm} layout="vertical">
          <Form.Item label="关键词" name="keyword" rules={[{ required: true, message: '请输入关键词' }]}>
            <Input placeholder="如：入耳 / 便携" />
          </Form.Item>
          <Form.Item label="匹配方式" name="match_type" initialValue="contains">
            <Select options={[{ value: 'contains', label: '包含' }, { value: 'exact', label: '精准' }]} />
          </Form.Item>
          <Form.Item label="占位型号（类型）" name="model_id" rules={[{ required: true, message: '请选择占位型号' }]}>
            <Select placeholder="选择无品牌/其他品牌下的型号" options={modelOptions} />
          </Form.Item>
          <Form.Item label="优先级（数字越小越先执行）" name="priority" initialValue={100}>
            <InputNumber min={1} max={9999} style={{ width: '100%' }} />
          </Form.Item>
          <Form.Item label="启用" name="is_active" valuePropName="checked" initialValue>
            <Switch />
          </Form.Item>
        </Form>
      </Modal>
    </Space>
  )
}

// ══════════════════════════════════════════════
// 主页面
// ══════════════════════════════════════════════
const RULE_TAB_KEYS = ['intervention', 'brand', 'rules', 'filtered', 'attr', 'correction', 'links', 'white_label']

function normalizeRuleTab(tab: string | null) {
  if (!tab || tab === 'noise') return 'intervention'
  return RULE_TAB_KEYS.includes(tab) ? tab : 'intervention'
}

export default function RulesPage() {
  const [searchParams, setSearchParams] = useSearchParams()
  const [activeTab, setActiveTab] = useState(() => normalizeRuleTab(searchParams.get('tab')))

  return (
    <Card>
      <Tabs
        activeKey={activeTab}
        onChange={(key) => {
          const nextTab = normalizeRuleTab(key)
          setActiveTab(nextTab)
          setSearchParams(nextTab !== 'intervention' ? { tab: nextTab } : {})
        }}
        items={[
          { key: 'intervention', label: '清洗干预规则', children: <InterventionRuleTab /> },
          { key: 'brand',      label: '品牌写法库', children: <BrandAliasTab /> },
          { key: 'rules',      label: '匹配规则',   children: <MatchRuleTab /> },
          { key: 'filtered',   label: '干扰项存档', children: <FilteredItemTab /> },
          { key: 'attr',       label: '属性规则',   children: <AttrRuleTab /> },
          { key: 'correction', label: '修正规则',   children: <CorrectionRulesTab /> },
          { key: 'links',      label: '干扰链接库', children: <InterferenceLinkTab /> },
          { key: 'white_label', label: '白牌归类',  children: <WhiteLabelTab /> },
        ]}
      />
    </Card>
  )
}
