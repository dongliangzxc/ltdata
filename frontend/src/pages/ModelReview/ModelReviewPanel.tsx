import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Card, Drawer, Empty, Form, Input, Modal, Select, Space, Switch, Table, Tabs, Tag, Typography, message } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import { useRequest } from 'ahooks'
import { sameExportScope, selectForExport } from './reviewExport'
import SpecValueInput from './SpecValueInput'
import CreateModelModal from '../../components/CreateModelModal'
import {
  approveModelReview, assignModelReview, exportModelReview, getModelReviewItems,
  listModelReviewBatches, listModelReviewGroups, listModels, saveModelReviewSpecs,
  type ModelItem, type ModelReviewGroup, type ModelReviewItemDetail,
  type ModelReviewSelection, type ModelReviewStatus,
} from '../../services/api'
import { formatModelLabel } from '../../utils/modelLabel'

const { Text } = Typography
const statusNames: Record<string, string> = {
  pending: '待补型号', text_only: 'URL映射待确认', disputed: '争议复核',
  model_pending: '机型待核对', attrs_pending: '待补属性', confirmed: '已人工确认', ai_confirmed: '模型确认',
}
const selectionOf = ({ key, status, item_count }: ModelReviewGroup): ModelReviewSelection => ({ key, status, count: item_count })
const rowKey = (group: ModelReviewSelection) => `${group.key}:${group.status}`

function RelatedItems({ job, group, keyword }: { job: number; group: ModelReviewSelection; keyword: string }) {
  const [page, setPage] = useState(1)
  const { data, loading } = useRequest(() => getModelReviewItems(job, group, page, keyword).then(r => r.data), {
    refreshDeps: [job, group.key, group.status, page, keyword],
  })
  return <Table size="small" rowKey="id" loading={loading} dataSource={data?.items} scroll={{ x: 600 }}
    columns={[
      { title: '商品ID', dataIndex: 'item_id', width: 130 },
      { title: '商品名称', dataIndex: 'item_name', render: (name, item) => item.item_url
        ? <a href={item.item_url} target="_blank" rel="noreferrer">{name}</a> : name },
      { title: '价格', dataIndex: 'price', width: 140, render: (value, item) => item.price_raw || value }, { title: '销量', dataIndex: 'sales_qty', width: 90 },
    ]} pagination={{ current: page, pageSize: 20, total: data?.total, onChange: setPage, showSizeChanger: false }} />
}

type ModelReviewPanelProps = {
  job: number
  initialStatus?: ModelReviewStatus | 'all'
  onChanged?: (job: number) => void | Promise<void>
  onBusyChange?: (busy: boolean) => void
}

export default function ModelReviewPanel({ job, initialStatus = 'all', onChanged, onBusyChange }: ModelReviewPanelProps) {
  const ready = Number.isSafeInteger(job) && job > 0
  const [status, setStatus] = useState<string>(initialStatus)
  const [keyword, setKeyword] = useState('')
  const [page, setPage] = useState(1)
  const [pageSelection, setSelected] = useState<ModelReviewGroup[]>([])
  const [allMatching, setAllMatching] = useState<ReturnType<typeof selectForExport>>()
  const [busy, setBusy] = useState(false)
  const [autoConfirmComplete, setAutoConfirmComplete] = useState(false)
  const [batch, setBatch] = useState<string>()
  const [assignGroups, setAssignGroups] = useState<ModelReviewGroup[]>([])
  const [chooseOpen, setChooseOpen] = useState(false)
  const [createOpen, setCreateOpen] = useState(false)
  const [models, setModels] = useState<ModelItem[]>([])
  const [modelId, setModelId] = useState<number>()
  const searchSeq = useRef(0)
  const detailSeq = useRef(0)
  const [editing, setEditing] = useState<ModelReviewGroup>()
  const [detail, setDetail] = useState<ModelReviewItemDetail>()
  const [detailLoading, setDetailLoading] = useState(false)
  const [specForm] = Form.useForm<Record<string, string>>()
  const { data, loading, error, refreshAsync } = useRequest(() => listModelReviewGroups(job, { status, keyword, page }).then(r => r.data), {
    ready, refreshDeps: [job, status, keyword, page],
  })
  const { data: batches, refreshAsync: refreshBatches } = useRequest(() => listModelReviewBatches(job).then(r => r.data), { ready, refreshDeps: [job] })
  const category = data?.category_code
  const selected = allMatching ? data?.items ?? [] : pageSelection
  const exportCount = allMatching?.expected_count ?? selected.reduce((sum, row) => sum + row.item_count, 0)
  useEffect(() => { setAllMatching(undefined) }, [job, status, keyword])
  useEffect(() => {
    if (allMatching && data && !loading && !sameExportScope(data, allMatching)) {
      setAllMatching(undefined)
      setSelected([])
      message.warning('筛选结果已变化，请重新勾选')
    }
  }, [allMatching, data, loading])
  useEffect(() => { setSelected([]); setEditing(undefined); setDetail(undefined); detailSeq.current += 1 }, [job, status, keyword, page])
  useEffect(() => { setBatch(undefined); setEditing(undefined); setDetail(undefined); setAutoConfirmComplete(false); detailSeq.current += 1 }, [job])
  useEffect(() => { setStatus(initialStatus); setPage(1) }, [initialStatus])
  useEffect(() => () => { onBusyChange?.(false) }, [onBusyChange])

  async function perform(action: () => Promise<void>) {
    setBusy(true)
    onBusyChange?.(true)
    try { await action() } catch { /* API interceptor displays the error; preserve inputs for retry. */ }
    finally { setBusy(false); onBusyChange?.(false) }
  }
  async function refresh() { setAllMatching(undefined); setSelected([]); await Promise.all([refreshAsync(), refreshBatches()]) }
  async function searchModels(value = '') {
    const seq = ++searchSeq.current
    try {
      const res = await listModels({ category_code: category, keyword: value, page_size: 100, exclude_placeholder: false, status: 'active' })
      if (seq === searchSeq.current) setModels(res.data.items)
    } catch { /* API interceptor */ }
  }
  function openAssign(groups: ModelReviewGroup[]) {
    setAssignGroups(groups); setModelId(undefined); setChooseOpen(true); void searchModels()
  }
  async function assign(id: number) {
    await perform(async () => {
      const { data: result } = await assignModelReview(job, assignGroups.map(selectionOf), id, keyword, autoConfirmComplete)
      message.success(`已保存 ${result.updated} 条：${result.confirmed} 条已人工确认，${result.model_pending} 条机型待核对`)
      setChooseOpen(false); setCreateOpen(false); await refresh(); await onChanged?.(job)
    })
  }
  async function openAttributes(group: ModelReviewGroup) {
    const seq = ++detailSeq.current
    setEditing(group); setDetail(undefined); setDetailLoading(true); specForm.resetFields()
    try {
      const res = await getModelReviewItems(job, selectionOf(group), 1, keyword)
      if (seq !== detailSeq.current) return
      setDetail(res.data); specForm.setFieldsValue(Object.fromEntries(Object.entries(res.data.specs).map(([name, value]) => [name, value ?? ''])))
    } catch { /* API interceptor */ }
    finally { if (seq === detailSeq.current) setDetailLoading(false) }
  }
  async function saveSpecs(confirm: boolean) {
    if (!editing?.model || !detail?.version) return
    const group = editing, model = editing.model, version = detail.version
    const values = specForm.getFieldsValue()
    const action = () => perform(async () => {
      const result = await saveModelReviewSpecs(job, {
        groups: [selectionOf(group)], model_id: model.id, version,
        specs: Object.fromEntries(Object.entries(values).map(([name, value]) => [name, value ?? null])), confirm, keyword,
      })
      message.success(confirm ? `已补齐型号属性，确认本组 ${result.data.confirmed} 条商品` : '型号属性已暂存')
      if (confirm) { setEditing(undefined); detailSeq.current += 1 }
      else { await openAttributes(group) }
      await refresh(); await onChanged?.(job)
    })
    if (confirm) Modal.confirm({ title: `保存属性并确认本组 ${group.item_count} 条商品？`,
      content: '属性会更新到当前型号，所有关联商品共用；仅确认本任务中本组已核对的商品。', onOk: action })
    else await action()
  }
  async function exportSelected() {
    await perform(async () => {
      const response = await exportModelReview(job, allMatching ?? { groups: selected.map(selectionOf) }, keyword)
      const url = URL.createObjectURL(response.data)
      const link = document.createElement('a'); link.href = url; link.download = '机型核对表.xlsx'; link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      setBatch(response.headers['x-review-batch']); await refreshBatches()
      message.success(`已导出 ${exportCount} 条商品，核对完成后请选择该批次确认通过。`)
    })
  }
  function approveBatch() {
    if (!batch) return
    const chosen = batches?.find(b => b.id === batch)
    Modal.confirm({ title: `确认此批 ${chosen?.count ?? ''} 条商品的机型已核对通过？`,
      content: '仅处理该导出批次中的商品：属性完整的直接人工确认，缺属性的进入待补属性。导出后机型或记录发生变化时，需要重新导出核对。',
      onOk: () => perform(async () => {
        const res = await approveModelReview(job, batch)
        message.success(`机型核对通过：${res.data.confirmed} 条已人工确认，${res.data.attrs_pending} 条待补属性`)
        setBatch(undefined); await refresh(); setStatus(res.data.attrs_pending ? 'attrs_pending' : 'confirmed'); setPage(1)
        await onChanged?.(job)
      }) })
  }
  const columns: ColumnsType<ModelReviewGroup> = [
    { title: '型号 / 产品系列', render: (_, group) => group.model
      ? <Space direction="vertical" size={0}><Text strong>{formatModelLabel(group.model)}</Text><Text type="secondary">{group.model.model_name}</Text></Space>
      : <Space direction="vertical" size={0}><Text type="secondary">未选型号</Text><Text>{group.sample_title}</Text></Space> },
    { title: '关联商品', dataIndex: 'item_count', width: 100, render: count => `${count} 条` },
    { title: '型号属性', width: 180, render: (_, group) => !group.model ? '—' : group.model.attributes_complete
      ? <Tag color="green">属性完整</Tag> : <Space direction="vertical" size={2}><Tag color="orange">属性待补</Tag><Text type="secondary">缺：{group.model.missing_required_specs?.join('、')}</Text></Space> },
    { title: '处理状态', dataIndex: 'status', width: 140, render: value => <Tag color={value === 'confirmed' ? 'green' : value === 'attrs_pending' ? 'blue' : 'orange'}>{statusNames[value]}</Tag> },
    { title: '操作', width: 190, render: (_, group) => <Space wrap>
      <Button type="link" size="small" onClick={() => openAssign([group])}>{group.model ? '更换型号' : '选择型号'}</Button>
      {group.model && <Button type="link" size="small" onClick={() => void openAttributes(group)}>{group.status === 'attrs_pending' ? '补型号属性' : '查看属性'}</Button>}
    </Space> },
  ]
  if (!ready) return <Alert type="error" message="请从清洗任务进入只补型号页面" />
  return <Space direction="vertical" size={16} style={{ width: '100%' }}>
    <Card title="型号核对与属性">
      <Alert type="info" showIcon style={{ marginBottom: 16 }} message={autoConfirmComplete
        ? '已开启直接确认：属性完整的型号选用后直接人工确认；缺属性的型号仍需导出核对后补属性。'
        : '先核对再确认：本页选用型号后统一进入机型待核对；核对通过后，属性完整的直接人工确认，缺属性的继续补属性。'} />
      <Space wrap style={{ marginBottom: 16 }}>
        <Switch id="model-review-auto-confirm" aria-label="属性完整时直接人工确认" checked={autoConfirmComplete} onChange={setAutoConfirmComplete} disabled={busy} />
        <label htmlFor="model-review-auto-confirm">属性完整时直接人工确认</label>
        <Text type="secondary">默认关闭，仅影响本视图后续选型，不改变已有记录或商品复核视图。</Text>
      </Space>
      <Tabs activeKey={status} onChange={value => { setStatus(value); setPage(1) }} items={[
        { key: 'all', label: `全部 ${Object.values(data?.counts ?? {}).reduce((a, b) => a + b, 0)} 条` },
        ...Object.entries(statusNames).map(([key, label]) => ({ key, label: `${label} ${data?.counts[key] ?? 0} 条` })),
      ]} />
      <Space wrap style={{ marginBottom: 16 }}>
        <Input.Search placeholder="搜索商品 / 品牌 / 系列 / 型号" allowClear onSearch={value => { setKeyword(value.trim()); setPage(1) }} style={{ width: 280 }} />
        <Button disabled={!selected.length || busy || loading || !!error} onClick={() => openAssign(selected)}>批量设置型号（{allMatching ? '本页' : ''}{selected.length}组）</Button>
        <Button disabled={!selected.length || busy || loading || !!error || selected.some(g => g.status !== 'model_pending')} loading={busy} onClick={() => void exportSelected()}>导出选中机型核对表</Button>
        {status === 'model_pending' && !loading && !error && (allMatching
          ? <Space wrap>
            <Text type="success" role="status">已跨页全选 {allMatching.expected_groups} 组，共 {exportCount} 条商品</Text>
            <Button type="link" size="small" disabled={busy} onClick={() => { setSelected(selected); setAllMatching(undefined) }}>仅选本页</Button>
          </Space>
          : <Text type="secondary">{selected.length ? `已选本页 ${selected.length} 组，共 ${exportCount} 条商品` : '勾选表头可一次导出所有页的筛选结果'}</Text>)}
      </Space>
      <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', marginBottom: 16 }}>
        <Select allowClear value={batch} onChange={setBatch} placeholder="选择已核对的导出批次" style={{ minWidth: 240, maxWidth: '100%' }}
          options={(batches ?? []).map(item => ({ value: item.id, label: `${new Date(item.created_at).toLocaleString('zh-CN')} · ${item.count} 条` }))} />
        <Button disabled={!batch || busy} onClick={approveBatch}>机型核对通过</Button>
        <Text type="secondary">导出批次保留 7 天。</Text>
      </div>
      <Table rowKey={rowKey} size="small" loading={loading} columns={columns} dataSource={data?.items} scroll={{ x: 900 }}
        rowSelection={{
          selectedRowKeys: selected.map(rowKey),
          getCheckboxProps: () => ({ disabled: loading || busy || !!error }),
          onChange: (_, rows, info) => {
            const scope = data && selectForExport(data, status, info.type, rows)
            setAllMatching(scope)
            setSelected(scope ? [] : rows)
          },
          preserveSelectedRowKeys: false,
        }}
        expandable={{ expandedRowRender: group => <RelatedItems job={job} group={selectionOf(group)} keyword={keyword} /> }}
        pagination={{ current: page, pageSize: 20, total: data?.total, onChange: setPage, showSizeChanger: false, showTotal: total => `共 ${total} 个型号/状态组` }} />
    </Card>
    <Modal open={chooseOpen} title={`为 ${assignGroups.reduce((n, g) => n + g.item_count, 0)} 条商品设置型号`} onCancel={() => setChooseOpen(false)}
      confirmLoading={busy} okButtonProps={{ disabled: !modelId }} onOk={() => modelId && void assign(modelId)}
      okText={autoConfirmComplete && models.find(m => m.id === modelId)?.attributes_complete === true ? '确认完成' : '保存型号，待核对'}>
      <Space direction="vertical" size={12} style={{ width: '100%' }}>
        <Select style={{ width: '100%' }} placeholder="搜索并选择型号" showSearch filterOption={false} onSearch={value => void searchModels(value)}
          value={modelId} onChange={setModelId} options={models.map(m => ({ value: m.id, label: `${formatModelLabel(m)}${m.attributes_complete === false ? ' · 属性待补' : ' · 属性完整'}` }))} />
        {models.find(m => m.id === modelId)?.attributes_complete === false && <Alert type="warning" message={`缺少：${models.find(m => m.id === modelId)?.missing_required_specs?.join('、')}`} />}
        <Button onClick={() => { setChooseOpen(false); setCreateOpen(true) }}>新建型号</Button>
      </Space>
    </Modal>
    <CreateModelModal open={createOpen} onCancel={() => { setCreateOpen(false); setChooseOpen(true) }} defaultCategoryCode={category}
      cleanJobId={job} onCreated={model => { setModels(prev => [model, ...prev]); setModelId(model.id); setCreateOpen(false); setChooseOpen(true); message.success('型号已创建并选中，点击保存以关联商品') }} />
    <Drawer width={720} open={Boolean(editing)} title={editing?.model ? formatModelLabel(editing.model) : '型号属性'}
      onClose={() => { if (!busy) { detailSeq.current += 1; setEditing(undefined); setDetail(undefined) } }}
      extra={editing?.status === 'attrs_pending' && <Space><Button loading={busy} disabled={!detail} onClick={() => void saveSpecs(false)}>暂存属性</Button><Button type="primary" loading={busy} disabled={!detail} onClick={() => void saveSpecs(true)}>保存并确认本组</Button></Space>}>
      {detailLoading ? <Text>正在加载型号属性…</Text> : !detail ? <Empty description="未能加载详情，请关闭后重试" /> : <Space direction="vertical" size={16} style={{ width: '100%' }}>
        <Alert type="info" message={editing?.status === 'attrs_pending'
          ? `修改的是型号公共属性；本任务本组已核对商品共 ${detail.total} 条。其他任务可读取属性，但不会自动人工确认。文本和数值输入可搜索已有取值，也可手填；选择提示后仍需保存。`
          : editing?.status === 'model_pending' ? '请先导出核对型号；核对通过后，属性完整的直接人工确认，缺属性的继续补属性。' : '当前为只读属性。'} />
        {detail.definitions.length === 0 ? <Empty description="当前品类未配置属性字段" /> : <Form form={specForm} layout="vertical" disabled={editing?.status !== 'attrs_pending'}>
          {detail.definitions.map(def => <Form.Item key={def.spec_name} name={def.spec_name} label={`${def.spec_name}${def.required ? '（必填）' : '（选填）'}`}>
            <SpecValueInput key={`${job}:${editing?.model?.id}:${detail.version}:${def.spec_name}:${editing?.status}`}
              job={job} model={editing?.model?.id ?? 0} definition={def} disabled={editing?.status !== 'attrs_pending'} />
          </Form.Item>)}
        </Form>}
        {editing && <RelatedItems job={job} group={selectionOf(editing)} keyword={keyword} />}
      </Space>}
    </Drawer>
  </Space>
}
