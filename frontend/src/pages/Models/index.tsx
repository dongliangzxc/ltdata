import { brandDisplay } from '../../utils/brandDisplay'
import { useMemo, useState } from 'react'
import {
  Card, Table, Button, Input, Space, Popconfirm, Modal, Form,
  InputNumber, message, Row, Col, Divider, Typography, Select, Tag, Alert, Flex
} from 'antd'
import {
  PlusOutlined, UploadOutlined, DownloadOutlined, EditOutlined, DeleteOutlined,
  MinusCircleOutlined, SwapOutlined, ExclamationCircleFilled,
} from '@ant-design/icons'
import { useRequest } from 'ahooks'
import {
  listModels, getModelDetail, createModel, updateModel, deleteModel,
  listModelAliases, addModelAlias, deleteModelAlias,
  listCategories, downloadModelTemplate, listModelExtraFields,
  batchUpdateModelsCategory, getModelCategoryCount, bulkDeleteModels,
} from '../../services/api'
import type { ModelItem as ApiModelItem, UserProfile } from '../../services/api'
import ImportMappingModal from '../../components/ImportMappingModal'
import CreateModelModal from '../../components/CreateModelModal'

const { Text } = Typography

function readStoredUser(): UserProfile | null {
  const raw = localStorage.getItem('auth_user')
  if (!raw) return null
  try {
    return JSON.parse(raw) as UserProfile
  } catch {
    return null
  }
}

type ModelSpec = {
  id?: number
  spec_name: string
  spec_value?: string | null
}

type ModelAlias = {
  id: number
  alias_code: string
}

type ModelItem = ApiModelItem

export default function ModelsPage() {
  const [search, setSearch] = useState<Record<string, string | undefined>>(() => {
    const params = new URLSearchParams(window.location.search)
    return { category_code: params.get('category') || undefined, keyword: params.get('model') || undefined }
  })
  const [page, setPage] = useState(1)
  const [pageSize, setPageSize] = useState(20)
  const [modalOpen, setModalOpen] = useState(false)
  const [createModalOpen, setCreateModalOpen] = useState(false)
  const [editingItem, setEditingItem] = useState<ModelItem | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [selectedRowKeys, setSelectedRowKeys] = useState<number[]>([])
  const [batchCategoryOpen, setBatchCategoryOpen] = useState(false)
  const [batchCategory, setBatchCategory] = useState<string | undefined>()
  const [batchSubmitting, setBatchSubmitting] = useState(false)
  const [bulkDeleteOpen, setBulkDeleteOpen] = useState(false)
  const [bulkDeleteCount, setBulkDeleteCount] = useState<number | null>(null)
  const [bulkCountLoading, setBulkCountLoading] = useState(false)
  const [bulkDeleting, setBulkDeleting] = useState(false)
  const [expandedSpecs, setExpandedSpecs] = useState<Record<number, ModelSpec[]>>({})
  const [form] = Form.useForm()
  const watchedCategoryCode = Form.useWatch('category_code', form)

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
      const res = await downloadModelTemplate()
      triggerDownload(res.data, '产品属性导入模板.xlsx')
    } catch {
      // handled by interceptor
    }
  }

  const [aliases, setAliases] = useState<ModelAlias[]>([])
  const [aliasInput, setAliasInput] = useState('')
  const [aliasLoading, setAliasLoading] = useState(false)

  const currentUser = readStoredUser()
  const { data: categoriesData } = useRequest(() => listCategories().then(r => r.data))
  const categoryOptions: { value: string; label: string }[] =
    (categoriesData ?? []).map((c: { code: string; name: string }) => ({
      value: c.code, label: `${c.name}（${c.code}）`
    }))
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter((option: { value: string; label: string }) => allowed.has(option.value))
  }, [categoryOptions, currentUser])

  const { data: extraFieldsData } = useRequest(() => listModelExtraFields().then(r => r.data))
  const extraFieldsByCategory = useMemo(() => {
    const map: Record<string, { field_key: string; field_label: string; required: boolean }[]> = {}
    for (const f of extraFieldsData ?? []) {
      if (!map[f.category_code]) map[f.category_code] = []
      map[f.category_code].push({ field_key: f.field_key, field_label: f.field_label, required: f.required })
    }
    return map
  }, [extraFieldsData])
  const visibleExtraFields = useMemo(() => {
    if (search.category_code) {
      return extraFieldsByCategory[search.category_code] ?? []
    }
    const seen = new Set<string>()
    const result: { field_key: string; field_label: string; required: boolean }[] = []
    for (const f of extraFieldsData ?? []) {
      if (seen.has(f.field_key)) continue
      seen.add(f.field_key)
      result.push({ field_key: f.field_key, field_label: f.field_label, required: f.required })
    }
    return result
  }, [search.category_code, extraFieldsByCategory, extraFieldsData])

  const editExtraFields = useMemo(() => {
    const code = watchedCategoryCode ?? editingItem?.category_code
    return code ? extraFieldsByCategory[code] ?? [] : []
  }, [watchedCategoryCode, editingItem, extraFieldsByCategory])

  const canQuery = !!search.category_code
  const queryParams = { ...search, page, page_size: pageSize, exclude_placeholder: false }
  const { data, loading, refresh } = useRequest(
    () => listModels(queryParams).then(r => r.data),
    { ready: canQuery, refreshDeps: [JSON.stringify(queryParams)] }
  )

  const openCreate = () => {
    setCreateModalOpen(true)
  }

  const openEdit = async (item: ModelItem) => {
    try {
      const res = await getModelDetail(item.id)
      const full: ModelItem = res.data
      setEditingItem(full)
      form.setFieldsValue({
        brand_code:    full.brand_code,
        model_code:    full.model_code,
        category_code: full.category_code,
        brand_name:    full.brand_name,
        model_name:    full.model_name,
        launch_year:   full.launch_year,
        launch_month:  full.launch_month,
        launch_week:   full.launch_week,
        launch_price:  full.launch_price,
        url:           full.url,
        series:        full.series,
        status:        full.status ?? 'active',
        operator:      full.operator,
        specs:         full.specs,
      })
      const aliasRes = await listModelAliases(item.id)
      setAliases(aliasRes.data)
    } catch {
      // handled by interceptor
    }
    setModalOpen(true)
  }

  const handleSubmit = async () => {
    const values = await form.validateFields()
    try {
      if (editingItem) {
        await updateModel(editingItem.id, values)
        message.success('更新成功')
      } else {
        await createModel(values)
        message.success('新增成功')
      }
      setModalOpen(false)
      refresh()
    } catch {
      // handled by interceptor
    }
  }

  const handleDelete = async (id: number) => {
    await deleteModel(id)
    message.success('已删除')
    refresh()
  }

  const handleAddAlias = async () => {
    if (!editingItem || !aliasInput.trim()) return
    setAliasLoading(true)
    try {
      const res = await addModelAlias(editingItem.id, aliasInput.trim())
      setAliases(prev => [...prev, res.data])
      setAliasInput('')
    } catch {
      // handled by interceptor
    } finally {
      setAliasLoading(false)
    }
  }

  const handleDeleteAlias = async (aliasId: number) => {
    if (!editingItem) return
    try {
      await deleteModelAlias(editingItem.id, aliasId)
      setAliases(prev => prev.filter(a => a.id !== aliasId))
    } catch {
      // handled by interceptor
    }
  }

  const handleExpand = async (expanded: boolean, record: ModelItem) => {
    if (expanded && !expandedSpecs[record.id]) {
      try {
        const res = await getModelDetail(record.id)
        setExpandedSpecs(prev => ({ ...prev, [record.id]: res.data.specs ?? [] }))
      } catch {
        // handled by interceptor
      }
    }
  }

  const handleBatchCategory = async () => {
    if (!batchCategory || selectedRowKeys.length === 0) return
    setBatchSubmitting(true)
    try {
      const res = await batchUpdateModelsCategory({ model_ids: selectedRowKeys, category_code: batchCategory })
      const { updated, errors } = res.data
      if (errors.length > 0) {
        message.warning(`已更新 ${updated} 条；${errors.length} 条失败：${errors.map(e => e.reason).join('；')}`)
      } else {
        message.success(`已更新 ${updated} 条型号的品类`)
      }
      setBatchCategoryOpen(false)
      setBatchCategory(undefined)
      setSelectedRowKeys([])
      refresh()
    } catch {
      // handled by interceptor
    } finally {
      setBatchSubmitting(false)
    }
  }

  const selectedCategoryLabel = useMemo(
    () => visibleCategoryOptions.find(o => o.value === search.category_code)?.label,
    [visibleCategoryOptions, search.category_code]
  )

  const openBulkDelete = async () => {
    const code = search.category_code
    if (!code) return
    setBulkDeleteOpen(true)
    setBulkDeleteCount(null)
    setBulkCountLoading(true)
    try {
      const res = await getModelCategoryCount(code)
      setBulkDeleteCount(res.data.count)
    } catch {
      // handled by interceptor
    } finally {
      setBulkCountLoading(false)
    }
  }

  const handleBulkDelete = async () => {
    const code = search.category_code
    if (!code) return
    setBulkDeleting(true)
    try {
      const res = await bulkDeleteModels(code)
      message.success(`已删除 ${res.data.deleted} 个型号`)
      setBulkDeleteOpen(false)
      setSelectedRowKeys([])
      setPage(1)
      refresh()
    } catch {
      // handled by interceptor
    } finally {
      setBulkDeleting(false)
    }
  }

  const columns = [
    { title: '品类', dataIndex: 'category_name', width: 110, render: (v: string | null) => v || '-' },
    { title: '品牌', dataIndex: 'brand_name', width: 120, render: (v: string | null, record: ModelItem) => brandDisplay(v, record.brand_code) },
    { title: '型号码', dataIndex: 'model_code', width: 130, render: (v: string | null) => v || <Tag color="warning">待补</Tag> },
    { title: '型号别名', dataIndex: 'model_name', ellipsis: true, render: (v: string | null) => v || '-' },
    ...visibleExtraFields.map(f => ({
      title: f.field_label,
      dataIndex: f.field_key,
      width: 120,
      ellipsis: true,
      render: (v: string | null) => v || '-',
    })),
    {
      title: '修改时间', dataIndex: 'updated_at', width: 140,
      render: (v: string | null) => v || '-'
    },
    {
      title: '状态', dataIndex: 'status', width: 70,
      render: (v: string) => (
        <span style={{ color: v === 'active' ? '#52c41a' : '#ff4d4f' }}>
          {v === 'active' ? '启用' : '停用'}
        </span>
      )
    },
    {
      title: '操作人', dataIndex: 'operator', width: 90,
      render: (v: string | null) => v || '-'
    },
    {
      title: '操作', width: 90, fixed: 'right' as const,
      render: (_: unknown, row: ModelItem) => (
        <Space size={4}>
          <Button type="link" size="small" icon={<EditOutlined />} onClick={() => openEdit(row)} />
          <Popconfirm title="确认删除该型号及其所有规格？" onConfirm={() => handleDelete(row.id)} okText="删除" cancelText="取消">
            <Button type="link" size="small" danger icon={<DeleteOutlined />} />
          </Popconfirm>
        </Space>
      )
    },
  ]

  const specColumns = [
    { title: '规格名称', dataIndex: 'spec_name', width: 200 },
    { title: '规格值', dataIndex: 'spec_value', render: (v: string | null) => v || '-' },
  ]

  return (
    <Card>
      <Flex vertical gap={12} style={{ marginBottom: 16 }}>
        <Space wrap size={8}>
          <Select
            placeholder="品类筛选"
            value={search.category_code}
            allowClear
            style={{ width: 150 }}
            options={visibleCategoryOptions}
            onChange={v => {
              setSearch(p => ({ ...p, category_code: v || undefined }))
              setPage(1)
              setSelectedRowKeys([])
            }}
          />
          <Input
            placeholder="搜索品牌"
            allowClear
            style={{ width: 150 }}
            onChange={e => { setSearch(p => ({ ...p, brand_code: e.target.value || undefined })); setPage(1) }}
          />
          <Input
            placeholder="搜索型号/名称"
            value={search.keyword}
            allowClear
            style={{ width: 180 }}
            onChange={e => { setSearch(p => ({ ...p, keyword: e.target.value || undefined })); setPage(1) }}
          />
          <Select
            placeholder="状态筛选"
            allowClear
            style={{ width: 120 }}
            options={[
              { value: 'active', label: '启用' },
              { value: 'inactive', label: '停用' },
            ]}
            onChange={v => { setSearch(p => ({ ...p, status: v || undefined })); setPage(1) }}
          />
        </Space>
        <Space wrap size={8}>
          <Button icon={<DownloadOutlined />} onClick={handleDownloadTemplate}>下载模板</Button>
          <Button icon={<UploadOutlined />} onClick={() => setImportOpen(true)}>Excel 导入</Button>
          <Button
            icon={<SwapOutlined />}
            disabled={selectedRowKeys.length === 0}
            onClick={() => { setBatchCategoryOpen(true); setBatchCategory(undefined) }}
          >
            批量改品类{selectedRowKeys.length > 0 ? `（${selectedRowKeys.length}）` : ''}
          </Button>
          <Button
            danger
            icon={<DeleteOutlined />}
            disabled={!search.category_code}
            title={search.category_code ? undefined : '请先在「品类筛选」中选择品类'}
            onClick={openBulkDelete}
          >
            一键删除
          </Button>
          <Button type="primary" icon={<PlusOutlined />} onClick={openCreate}>新增型号</Button>
        </Space>
      </Flex>

      {!canQuery ? (
        <Alert
          type="info"
          showIcon
          message="请先选择品类，再查看型号列表"
          description="为避免直接加载全部型号，产品属性管理需要先选择品类。"
        />
      ) : (
        <Table
          dataSource={data?.items ?? []}
          columns={columns}
          rowKey="id"
          size="small"
          loading={loading}
          scroll={{ x: 'max-content' }}
          rowSelection={{
            selectedRowKeys,
            onChange: keys => setSelectedRowKeys(keys as number[]),
          }}
          expandable={{
            onExpand: handleExpand,
            expandedRowRender: (record: ModelItem) => {
              const specs = expandedSpecs[record.id]
              if (!specs) return <Text type="secondary">加载中...</Text>
              if (specs.length === 0) return <Text type="secondary">暂无规格参数</Text>
              return (
                <Table
                  dataSource={specs}
                  columns={specColumns}
                  rowKey={(_, i) => String(i)}
                  size="small"
                  pagination={false}
                  style={{ margin: '8px 0' }}
                />
              )
            },
          }}
          pagination={{
            current: page,
            pageSize,
            total: data?.total ?? 0,
            showSizeChanger: true,
            showTotal: t => `共 ${t} 条`,
            onChange: (p, ps) => { setPage(p); setPageSize(ps) },
          }}
        />
      )}

      <ImportMappingModal
        open={importOpen}
        module="model"
        standardFields={[
          { value: 'brand_code', label: '品牌码', required: true },
          { value: 'model_code', label: '型号码', required: true },
          { value: 'category_code', label: '品类码' },
          { value: 'brand_name', label: '品牌名' },
          { value: 'model_name', label: '型号名' },
          { value: 'launch_year', label: '上市年' },
          { value: 'launch_month', label: '上市月' },
          { value: 'launch_week', label: '上市周' },
          { value: 'launch_price', label: '上市价' },
          { value: 'url', label: '链接' },
          { value: 'series', label: '产品系列' },
        ]}
        headersUrl="/models/headers"
        confirmUrl="/models/confirm"
        onSuccess={() => { refresh() }}
        onClose={() => setImportOpen(false)}
      />

      <CreateModelModal
        open={createModalOpen}
        categoryOptions={visibleCategoryOptions}
        onCancel={() => setCreateModalOpen(false)}
        onCreated={() => {
          setCreateModalOpen(false)
          refresh()
        }}
      />

      <Modal
        title={`批量修改品类（已选 ${selectedRowKeys.length} 条）`}
        open={batchCategoryOpen}
        onOk={handleBatchCategory}
        onCancel={() => setBatchCategoryOpen(false)}
        okText="确定修改"
        cancelText="取消"
        confirmLoading={batchSubmitting}
        okButtonProps={{ disabled: !batchCategory }}
        width={440}
      >
        <Form layout="vertical" style={{ marginTop: 8 }}>
          <Form.Item label="目标品类" required>
            <Select
              placeholder="请选择目标品类"
              showSearch
              style={{ width: '100%' }}
              options={visibleCategoryOptions}
              value={batchCategory}
              onChange={setBatchCategory}
              filterOption={(input, opt) => (opt?.label as string ?? '').toLowerCase().includes(input.toLowerCase())}
            />
          </Form.Item>
        </Form>
      </Modal>

      <Modal
        title={
          <Space size={8}>
            <ExclamationCircleFilled style={{ color: '#faad14' }} />
            按品类一键删除
          </Space>
        }
        open={bulkDeleteOpen}
        onCancel={() => setBulkDeleteOpen(false)}
        onOk={handleBulkDelete}
        okText="确认删除"
        okButtonProps={{ danger: true, disabled: bulkCountLoading || bulkDeleteCount === 0 }}
        confirmLoading={bulkDeleting}
        destroyOnClose
        width={460}
      >
        <Alert
          type="error"
          showIcon
          message={
            <span>
              将删除 <Text strong>{selectedCategoryLabel || search.category_code}</Text> 品类下全部型号
              {bulkCountLoading
                ? '（统计中…）'
                : bulkDeleteCount != null
                  ? <>，共 <Text strong style={{ color: '#cf1322' }}>{bulkDeleteCount}</Text> 条</>
                  : null}
            </span>
          }
          description="删除后不可恢复，并会解除历史映射、URL 映射、匹配结果的型号关联；被匹配规则引用的型号将阻止本次删除。"
        />
      </Modal>

      <Modal
        title="编辑型号"
        open={modalOpen}
        onOk={handleSubmit}
        onCancel={() => setModalOpen(false)}
        okText="保存"
        cancelText="取消"
        width={620}
      >
        <Form form={form} layout="vertical" style={{ marginTop: 8 }}>
          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>基本信息</Divider>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item label="品类" name="category_code">
                <Select placeholder="请选择品类" allowClear options={visibleCategoryOptions} showSearch
                  filterOption={(input, opt) => (opt?.label as string ?? '').toLowerCase().includes(input.toLowerCase())} />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item label="品牌码" name="brand_code" rules={[{ required: true, message: '请填写品牌码' }]}>
                <Input placeholder="如 SONY" />
              </Form.Item>
            </Col>
            <Col span={8}>
              <Form.Item label="型号码" name="model_code">
                <Input placeholder="可留空（存空值）" />
              </Form.Item>
            </Col>
          </Row>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item label="品牌名称" name="brand_name">
                <Input />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item label="型号名称" name="model_name">
                <Input />
              </Form.Item>
            </Col>
          </Row>
          {editExtraFields.length > 0 ? (
            <Row gutter={12}>
              {editExtraFields.map(f => (
                <Col span={12} key={f.field_key}>
                  <Form.Item label={f.field_label} name={f.field_key} preserve={false}
                    rules={f.required ? [{ required: true, message: `请填写${f.field_label}` }] : []}>
                    <Input placeholder={`请填写${f.field_label}`} />
                  </Form.Item>
                </Col>
              ))}
            </Row>
          ) : null}
          <Row gutter={12}>
            <Col span={6}>
              <Form.Item label="上市年" name="launch_year">
                <InputNumber style={{ width: '100%' }} min={2000} max={2099} />
              </Form.Item>
            </Col>
            <Col span={6}>
              <Form.Item label="上市月" name="launch_month">
                <InputNumber style={{ width: '100%' }} min={1} max={12} />
              </Form.Item>
            </Col>
            <Col span={6}>
              <Form.Item label="上市周" name="launch_week">
                <InputNumber style={{ width: '100%' }} min={1} max={53} />
              </Form.Item>
            </Col>
            <Col span={6}>
              <Form.Item label="上市价格" name="launch_price">
                <InputNumber style={{ width: '100%' }} min={0} precision={2} prefix="¥" />
              </Form.Item>
            </Col>
          </Row>
          <Form.Item label="网址" name="url">
            <Input placeholder="https://..." />
          </Form.Item>
          <Row gutter={12}>
            <Col span={8}>
              <Form.Item label="状态" name="status" initialValue="active">
                <Select options={[
                  { value: 'active', label: '启用' },
                  { value: 'inactive', label: '停用' },
                ]} />
              </Form.Item>
            </Col>
            <Col span={16}>
              <Form.Item label="操作人" name="operator">
                <Input placeholder="如 alice" />
              </Form.Item>
            </Col>
          </Row>

          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>规格参数</Divider>
          <Form.List name="specs">
            {(fields, { add, remove }) => (
              <>
                {fields.map(({ key, name }) => (
                  <Row key={key} gutter={8} align="middle" style={{ marginBottom: 6 }}>
                    <Col span={10}>
                      <Form.Item name={[name, 'spec_name']} noStyle rules={[{ required: true, message: '请填写规格名称' }]}>
                        <Input placeholder="规格名称*" />
                      </Form.Item>
                    </Col>
                    <Col span={12}>
                      <Form.Item name={[name, 'spec_value']} noStyle>
                        <Input placeholder="规格值（多值逗号分隔）" />
                      </Form.Item>
                    </Col>
                    <Col span={2} style={{ textAlign: 'center' }}>
                      <MinusCircleOutlined onClick={() => remove(name)} style={{ color: '#ff4d4f', cursor: 'pointer' }} />
                    </Col>
                  </Row>
                ))}
                <Button type="dashed" onClick={() => add()} icon={<PlusOutlined />} block style={{ marginTop: 4 }}>
                  添加规格
                </Button>
              </>
            )}
          </Form.List>

          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>别名</Divider>
          {editingItem ? (
            <>
              <div style={{ marginBottom: 8 }}>
                {aliases.map(a => (
                  <div key={a.id} style={{ display: 'flex', alignItems: 'center', marginBottom: 4 }}>
                    <span style={{ flex: 1, fontSize: 13 }}>{a.alias_code}</span>
                    <Popconfirm
                      title="确认删除该别名？"
                      onConfirm={() => handleDeleteAlias(a.id)}
                      okText="删除"
                      cancelText="取消"
                    >
                      <Button type="link" size="small" danger icon={<MinusCircleOutlined />} />
                    </Popconfirm>
                  </div>
                ))}
                {aliases.length === 0 && (
                  <div style={{ fontSize: 12, color: '#aaa' }}>暂无别名</div>
                )}
              </div>
              <Space.Compact style={{ width: '100%' }}>
                <Input
                  placeholder="输入别名后回车或点击添加"
                  value={aliasInput}
                  onChange={e => setAliasInput(e.target.value)}
                  onPressEnter={handleAddAlias}
                  style={{ flex: 1 }}
                />
                <Button
                  type="primary"
                  loading={aliasLoading}
                  onClick={handleAddAlias}
                  icon={<PlusOutlined />}
                >
                  添加
                </Button>
              </Space.Compact>
            </>
          ) : (
            <div style={{ fontSize: 12, color: '#aaa' }}>新增型号保存后再添加别名</div>
          )}
        </Form>
      </Modal>
    </Card>
  )
}
