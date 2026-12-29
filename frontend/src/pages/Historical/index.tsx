import { useMemo, useState, useEffect, useRef } from 'react'
import {
  Tabs, Table, Button, Upload, Space, Select, Tag, Popconfirm, message, Input, Card, Statistic, Alert, Form
} from 'antd'
import { InboxOutlined, DeleteOutlined, DownloadOutlined } from '@ant-design/icons'
import type { UploadProps } from 'antd'
import type { ColumnsType } from 'antd/es/table'
import ProgressModal from '../../components/ProgressModal'
import {
  parseHistoricalImport,
  previewHistoricalImport,
  startHistoricalImportJob,
  getHistoricalImportJob,
  mergeHistoricalBatches,
  listHistoricalBatches,
  listHistoricalMappings,
  deleteHistoricalMapping,
  deleteHistoricalBatch,
  startHistoricalExportJob,
  getHistoricalExportJob,
  downloadHistoricalExport,
  downloadHistoricalTemplate,
  type HistoricalBatchItem,
  type HistoricalExportJob,
  type HistoricalImportJob,
  type HistoricalImportJobFile,
  type HistoricalImportPreview,
  type HistoricalImportResult,
  type HistoricalMappingItem,
  type UserProfile,
} from '../../services/api'
import { useCategoryOptions } from '../../hooks/useCategoryOptions'

const { Dragger } = Upload
const PAGE_SIZE = 20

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

function formatDateTime(value: string | null | undefined) {
  return value ? value.slice(0, 19) : '-'
}

// ─── Tab 1: 导入历史确认结果 ─────────────────────────────────────
function ImportTab() {
  const [uploading, setUploading] = useState(false)
  const [confirming, setConfirming] = useState(false)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [preview, setPreview] = useState<HistoricalImportPreview | null>(null)
  const [multiPreviews, setMultiPreviews] = useState<HistoricalImportPreview[]>([])
  const [mapping, setMapping] = useState<Record<string, string>>({})
  const [sheetName, setSheetName] = useState<string>()
  const [categoryCode, setCategoryCode] = useState<string | undefined>()
  const [result, setResult] = useState<HistoricalImportResult | null>(null)
  const [batches, setBatches] = useState<HistoricalBatchItem[]>([])
  const [downloadingBatch, setDownloadingBatch] = useState<string>()
  const [selectedBatches, setSelectedBatches] = useState<string[]>([])
  const [merging, setMerging] = useState(false)
  const [job, setJob] = useState<HistoricalImportJob | null>(null)
  const [jobVisible, setJobVisible] = useState(false)
  const [exportJob, setExportJob] = useState<HistoricalExportJob | null>(null)
  const [exportJobVisible, setExportJobVisible] = useState(false)
  const pendingUploadFilesRef = useRef<File[]>([])
  const uploadTimerRef = useRef<number | undefined>(undefined)
  const currentUser = readStoredUser()
  const { options: categoryOptions, loading: categoryLoading } = useCategoryOptions()
  const visibleCategoryOptions = useMemo(() => {
    if (!currentUser) return categoryOptions
    if (currentUser.is_admin === 1) return categoryOptions
    if (!currentUser.category_permissions?.length) return categoryOptions
    const allowed = new Set(currentUser.category_permissions)
    return categoryOptions.filter(c => allowed.has(c.value))
  }, [categoryOptions, currentUser])

  const loadBatches = async () => {
    const res = await listHistoricalBatches()
    setBatches(res.data)
  }

  useEffect(() => { loadBatches() }, [])

  const applyPreview = (nextPreview: HistoricalImportPreview) => {
    setPreview(nextPreview)
    setMultiPreviews([])
    setMapping(nextPreview.mapping)
    setSheetName(nextPreview.sheet_name)
    setCategoryCode(nextPreview.category_code || undefined)
  }

  const handleUpload = async (files: File[]) => {
    if (!files.length) return
    setUploading(true)
    try {
      if (files.length === 1) {
        const formData = new FormData()
        formData.append('file', files[0])
        const res = await parseHistoricalImport(formData)
        applyPreview(res.data)
        setResult(null)
        message.success('解析完成，请确认 sheet、字段映射和预览后再导入')
      } else {
        const parsed: HistoricalImportPreview[] = []
        for (const file of files) {
          const formData = new FormData()
          formData.append('file', file)
          const res = await parseHistoricalImport(formData)
          parsed.push(res.data)
        }
        setPreview(null)
        setMultiPreviews(parsed)
        setResult(null)
        message.success(`已解析 ${parsed.length} 个文件，确认后将合并为同一批次导入`)
      }
    } finally {
      setUploading(false)
    }
  }

  const handleDownloadTemplate = async () => {
    try {
      const res = await downloadHistoricalTemplate()
      const url = window.URL.createObjectURL(new Blob([res.data], { type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet' }))
      const a = document.createElement('a')
      document.body.appendChild(a)
      a.href = url
      a.download = '历史库映射导入模板.xlsx'
      a.click()
      document.body.removeChild(a)
      setTimeout(() => window.URL.revokeObjectURL(url), 100)
    } catch {
      message.error('模板下载失败，请重试')
    }
  }

  const refreshPreview = async (nextSheetName = sheetName, nextMapping = mapping, nextCategoryCode = categoryCode) => {
    if (!preview || !nextSheetName) return
    setPreviewLoading(true)
    try {
      const res = await previewHistoricalImport({
        temp_file_id: preview.temp_file_id,
        sheet_name: nextSheetName,
        mapping: nextMapping,
        category_code: nextCategoryCode,
      })
      applyPreview(res.data)
    } finally {
      setPreviewLoading(false)
    }
  }

  const updateMapping = (field: string, column?: string) => {
    const nextMapping = { ...mapping }
    if (column) nextMapping[field] = column
    else delete nextMapping[field]
    setMapping(nextMapping)
  }

  const runImportJob = async (files: HistoricalImportJobFile[]) => {
    if (!files.length) return
    setConfirming(true)
    setJob(null)
    setJobVisible(true)
    try {
      const res = await startHistoricalImportJob({ files })
      let current = res.data
      setJob(current)
      while (current.status === 'pending' || current.status === 'running') {
        await new Promise(resolve => setTimeout(resolve, 2000))
        const next = await getHistoricalImportJob(current.job_id)
        current = next.data
        setJob(current)
      }
      if (current.status === 'done' && current.result) {
        setResult(current.result)
        setPreview(null)
        setMultiPreviews([])
        message.success(`导入完成：成功 ${current.result.success} 条，新增 ${current.result.created} 条，更新 ${current.result.updated} 条`)
        loadBatches()
      } else if (current.status === 'error') {
        message.error(current.error_msg || '导入失败')
      }
    } catch {
      setJobVisible(false)
    } finally {
      setConfirming(false)
    }
  }

  const handleConfirm = async () => {
    if (!preview || !sheetName) return
    await runImportJob([{
      temp_file_id: preview.temp_file_id,
      sheet_name: sheetName,
      mapping,
      category_code: categoryCode,
    }])
  }

  const handleConfirmMulti = async () => {
    if (!multiPreviews.length) return
    await runImportJob(multiPreviews.map(item => ({
      temp_file_id: item.temp_file_id,
      sheet_name: item.sheet_name,
      mapping: item.mapping,
      category_code: item.category_code,
    })))
  }

  const handleMergeBatches = async () => {
    if (selectedBatches.length < 2) return
    setMerging(true)
    try {
      const res = await mergeHistoricalBatches({ batches: selectedBatches })
      message.success(`已合并 ${selectedBatches.length} 个批次，共 ${res.data.updated} 条`)
      setSelectedBatches([])
      loadBatches()
    } finally {
      setMerging(false)
    }
  }

  const handleDeleteBatch = async (batch: string) => {
    await deleteHistoricalBatch(batch)
    message.success('批次已删除')
    loadBatches()
    setResult(null)
  }

  const handleDownloadBatch = async (batch: string) => {
    setDownloadingBatch(batch)
    setExportJob(null)
    setExportJobVisible(true)
    try {
      const res = await startHistoricalExportJob({ import_batch: batch })
      let current = res.data
      setExportJob(current)
      while (current.status === 'pending' || current.status === 'running') {
        await new Promise(resolve => setTimeout(resolve, 1500))
        const next = await getHistoricalExportJob(current.job_id)
        current = next.data
        setExportJob(current)
      }
      if (current.status === 'done' && current.download_url) {
        const { data } = await downloadHistoricalExport(current.download_url)
        const url = URL.createObjectURL(data)
        const a = document.createElement('a')
        document.body.appendChild(a)
        a.href = url
        a.download = current.filename || `historical_export_${batch}.xlsx`
        a.click()
        document.body.removeChild(a)
        setTimeout(() => URL.revokeObjectURL(url), 1000)
        message.success('导出完成，文件开始下载')
      } else {
        message.error(current.error_msg || '导出失败，请重试')
      }
    } catch {
      message.error('批次下载失败，请检查登录状态后重试')
      setExportJobVisible(false)
    } finally {
      setDownloadingBatch(undefined)
    }
  }

  const uploadProps: UploadProps = {
    multiple: true,
    accept: '.xlsx,.xls',
    showUploadList: false,
    disabled: uploading || confirming,
    customRequest: ({ file, onSuccess }) => {
      pendingUploadFilesRef.current.push(file as File)
      if (uploadTimerRef.current) window.clearTimeout(uploadTimerRef.current)
      uploadTimerRef.current = window.setTimeout(() => {
        const files = [...pendingUploadFilesRef.current]
        pendingUploadFilesRef.current = []
        uploadTimerRef.current = undefined
        handleUpload(files)
      }, 100)
      onSuccess?.({})
    },
  }

  const currentIssues = preview?.issues ?? []
  const categoryLabel = (code: string | null | undefined) => {
    if (!code) return '未识别'
    return categoryOptions.find(option => option.value === code)?.label || code
  }
  const multiIssues = multiPreviews.flatMap(item =>
    item.issues.map(issue => `${item.filename}：${issue}`)
  )

  const previewColumns = preview?.preview[0]
    ? Object.keys(preview.preview[0]).map(key => ({
      title: key,
      dataIndex: key,
      key,
      width: 120,
      render: (v: string | null) => v || '-',
    }))
    : []

  return (
    <Space direction="vertical" style={{ width: '100%' }} size="large">
      <Space style={{ width: '100%', justifyContent: 'flex-end' }}>
        <Button icon={<DownloadOutlined />} onClick={handleDownloadTemplate}>下载导入模板</Button>
      </Space>
      <Dragger {...uploadProps}>
        <p className="ant-upload-drag-icon"><InboxOutlined /></p>
        <p>{uploading ? '正在上传并解析文件，请不要刷新页面' : '点击或拖拽 Excel 文件到此处导入历史库数据（支持多选合并）'}</p>
        <p style={{ color: '#888', fontSize: 12 }}>
          必填列：商场或渠道 / 标题 / 年 / 月；推荐列：周 / 报告类型 / 品类 / 品牌 / 型号 / 机型或系列 / 品类码 / 品牌码 / 型号码 / 销额 / 销量 / 单价 / 网址。型号和型号码可留空。“无”“待补”“待补型号”按空值处理，仅有品牌时可导入，标准型号显示待补。
          数据库过大时，可按年份/月份拆成多个文件一次多选上传，系统会合并为同一批次导入。
        </p>
      </Dragger>

      {uploading && (
        <Alert type="info" showIcon message="解析处理中" description="正在识别 sheet、列映射和预览数据，确认后才会正式写入历史库。" />
      )}

      {preview && (
        <Card title="导入确认" loading={previewLoading}>
          <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Space wrap>
              <Tag color="blue">文件：{preview.filename}</Tag>
              <Tag color="blue">总行数：{preview.total_rows}</Tag>
            </Space>
            <Space wrap>
              <Card size="small"><Statistic title="可导入" value={preview.stats.importable_rows} suffix="行" /></Card>
              <Card size="small"><Statistic title="缺必要字段" value={preview.stats.missing_required_rows} suffix="行" /></Card>
              <Card size="small"><Statistic title="未建型号" value={preview.stats.missing_model_rows} suffix="行" /></Card>
              <Card size="small"><Statistic title="将自动建型号" value={preview.stats.auto_create_model_count} suffix="个" /></Card>
            </Space>
            {preview.stats.sampled && (
              <Alert
                type="info"
                showIcon
                message="大文件预览为抽样统计"
                description={`为避免解析超时，预览统计基于前 ${preview.stats.sample_rows ?? 0} 行；确认导入时会处理全部 ${preview.total_rows} 行。`}
              />
            )}
            {currentIssues.length > 0 && (
              <Alert type="warning" showIcon message="需要确认" description={currentIssues.join('；')} />
            )}
            {preview.stats.auto_create_model_count > 0 && (
              <Alert
                type="info"
                showIcon
                message="确认导入时会自动创建缺失型号"
                description="自动创建只写入品牌、型号、品类等基础信息；型号属性仍由产品字段定义和产品属性管理维护。"
              />
            )}
            <Form layout="vertical">
              <Form.Item label="数据 Sheet">
                <Select
                  value={sheetName}
                  style={{ width: 260 }}
                  options={preview.sheets.map(s => ({ value: s, label: s }))}
                  onChange={value => { setSheetName(value); refreshPreview(value, mapping, categoryCode) }}
                />
              </Form.Item>
              <Form.Item label="品类">
                <Select
                  allowClear
                  showSearch
                  optionFilterProp="label"
                  loading={categoryLoading}
                  placeholder="选择品类"
                  value={categoryCode}
                  style={{ width: 260 }}
                  options={visibleCategoryOptions}
                  onChange={value => { setCategoryCode(value); refreshPreview(sheetName, mapping, value) }}
                />
              </Form.Item>
            </Form>
            <Table
              size="small"
              title={() => '字段映射'}
              dataSource={Object.entries(preview.standard_fields).map(([field, label]) => ({ field, label }))}
              rowKey="field"
              pagination={false}
              columns={[
                { title: '标准字段', dataIndex: 'label', key: 'label', width: 140 },
                {
                  title: 'Excel 列', key: 'column',
                  render: (_: unknown, record: { field: string }) => (
                    <Select
                      allowClear
                      showSearch
                      optionFilterProp="label"
                      style={{ width: 220 }}
                      value={mapping[record.field]}
                      options={preview.columns.map(col => ({ value: col, label: col }))}
                      onChange={value => updateMapping(record.field, value)}
                    />
                  ),
                },
              ]}
            />
            <Button onClick={() => refreshPreview()} loading={previewLoading}>刷新预览</Button>
            <Table
              size="small"
              title={() => '标准化预览（前 20 行）'}
              dataSource={preview.preview.map((row, index) => ({ ...row, __index: index }))}
              rowKey="__index"
              columns={previewColumns}
              pagination={false}
              scroll={{ x: 1800 }}
            />
            <Space>
              <Button type="primary" onClick={handleConfirm} loading={confirming} disabled={currentIssues.length > 0}>
                确认导入
              </Button>
              <Button onClick={() => setPreview(null)} disabled={confirming}>取消</Button>
            </Space>
          </Space>
        </Card>
      )}

      {multiPreviews.length > 0 && (
        <Card title={`多文件合并导入确认（${multiPreviews.length} 个文件）`}>
          <Space direction="vertical" style={{ width: '100%' }} size="middle">
            <Alert
              type="info"
              showIcon
              message="多个文件将合并为同一批次导入"
              description="每个文件使用系统识别出的 sheet、字段映射和品类；如需逐文件调整映射，请取消后单独上传。"
            />
            <Table
              size="small"
              dataSource={multiPreviews}
              rowKey={record => record.temp_file_id}
              pagination={false}
              columns={[
                { title: '文件名', dataIndex: 'filename', key: 'filename' },
                { title: 'Sheet', dataIndex: 'sheet_name', key: 'sheet_name', width: 140 },
                {
                  title: '品类', key: 'category', width: 140,
                  render: (_: unknown, record: HistoricalImportPreview) => categoryLabel(record.category_code),
                },
                { title: '总行数', dataIndex: 'total_rows', key: 'total_rows', width: 100 },
                {
                  title: '字段映射', key: 'mapping', width: 100,
                  render: (_: unknown, record: HistoricalImportPreview) => `${Object.keys(record.mapping).length} 个`,
                },
                {
                  title: '提示', key: 'issues',
                  render: (_: unknown, record: HistoricalImportPreview) => record.issues.length ? record.issues.join('；') : '-',
                },
              ]}
            />
            {multiIssues.length > 0 && (
              <Alert type="warning" showIcon message="需要确认" description={multiIssues.join('；')} />
            )}
            <Space>
              <Button
                type="primary"
                onClick={handleConfirmMulti}
                loading={confirming}
                disabled={multiIssues.length > 0}
              >
                确认合并导入
              </Button>
              <Button onClick={() => setMultiPreviews([])} disabled={confirming}>取消</Button>
            </Space>
          </Space>
        </Card>
      )}

      {result && (
        <Space direction="vertical" style={{ width: '100%' }}>
          <Space wrap>
            <Card size="small"><Statistic title="批次" value={result.import_batch} /></Card>
            <Card size="small"><Statistic title="成功" value={result.success} suffix="条" /></Card>
            <Card size="small"><Statistic title="新增" value={result.created} suffix="条" /></Card>
            <Card size="small"><Statistic title="更新" value={result.updated} suffix="条" /></Card>
            <Card size="small"><Statistic title="失败" value={result.errors.length} suffix="条" /></Card>
          </Space>
          {result.errors.length > 0 && (
            <Table
              size="small"
              dataSource={result.errors}
              rowKey={(_, index) => String(index)}
              pagination={false}
              columns={[
                { title: '文件', dataIndex: 'file', key: 'file', width: 220 },
                { title: '行号', dataIndex: 'row', key: 'row', width: 80 },
                { title: '失败原因', dataIndex: 'reason', key: 'reason' },
              ]}
              title={() => `失败明细（${result.errors.length}${result.errors_truncated ? '，仅展示前 5000 条' : ''} 条）`}
            />
          )}
        </Space>
      )}

      <Space style={{ width: '100%', justifyContent: 'space-between' }}>
        <span style={{ color: '#888' }}>已选择 {selectedBatches.length} 个批次</span>
        <Popconfirm
          title="确认将所选批次合并为一个批次？"
          description="仅合并批次归属，不会删除或重复写入历史数据。"
          onConfirm={handleMergeBatches}
          disabled={selectedBatches.length < 2}
        >
          <Button
            disabled={selectedBatches.length < 2}
            loading={merging}
          >
            合并所选批次
          </Button>
        </Popconfirm>
      </Space>
      <Table<HistoricalBatchItem>
        title={() => '历史导入批次'}
        dataSource={batches}
        rowKey={(r) => r.batch}
        rowSelection={{
          selectedRowKeys: selectedBatches,
          onChange: keys => setSelectedBatches(keys.map(String)),
        }}
        pagination={false}
        columns={[
          { title: '批次名称', dataIndex: 'batch', key: 'batch' },
          { title: '条数', dataIndex: 'count', key: 'count', width: 80 },
          { title: '更新时间', dataIndex: 'updated_at', key: 'updated_at', width: 180, render: formatDateTime },
          {
            title: '操作', key: 'action', width: 200,
            render: (_: unknown, record: HistoricalBatchItem) => (
              <Space>
                <Button
                  type="link"
                  size="small"
                  icon={<DownloadOutlined />}
                  loading={downloadingBatch === record.batch}
                  onClick={() => handleDownloadBatch(record.batch)}
                >
                  下载
                </Button>
                <Popconfirm
                  title="确认删除该批次所有历史结果？"
                  onConfirm={() => handleDeleteBatch(record.batch)}
                >
                  <Button type="link" danger size="small" icon={<DeleteOutlined />}>删除批次</Button>
                </Popconfirm>
              </Space>
            ),
          },
        ]}
      />
      <ProgressModal
        visible={jobVisible}
        title={job ? `历史库导入：${job.filename || ''}${job.total_files > 1 ? ` 等 ${job.total_files} 个文件` : ''}` : '历史库导入'}
        progress={job?.progress ?? 0}
        errorMsg={job?.status === 'error' ? (job?.error_msg ?? '导入失败') : undefined}
        stageLabel={job?.stage_label}
        totalRows={job?.total_rows}
        processedRows={job?.processed_rows}
        insertedRows={job?.success_rows}
        onClose={
          job && ['done', 'error', 'cancelled'].includes(job.status)
            ? () => setJobVisible(false)
            : undefined
        }
      />
      <ProgressModal
        visible={exportJobVisible}
        title={exportJob ? `历史库导出：${exportJob.import_batch || '全部批次'}` : '历史库导出'}
        progress={exportJob?.progress ?? 0}
        errorMsg={exportJob?.status === 'error' ? (exportJob?.error_msg ?? '导出失败') : undefined}
        stageLabel={exportJob ? (exportJob.status === 'done' ? '导出完成' : '正在生成 Excel') : undefined}
        totalRows={exportJob?.total_rows}
        processedRows={exportJob?.processed_rows}
        onClose={
          exportJob && ['done', 'error'].includes(exportJob.status)
            ? () => setExportJobVisible(false)
            : undefined
        }
      />
    </Space>
  )
}

// ─── Tab 2: 历史结果管理 ────────────────────────────────────────
function MappingTab() {
  const [data, setData] = useState<HistoricalMappingItem[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [platform, setPlatform] = useState<string | undefined>()
  const [batch, setBatch] = useState<string | undefined>()
  const [categoryCode, setCategoryCode] = useState<string | undefined>()
  const [month, setMonth] = useState<string>()
  const [modelKeyword, setModelKeyword] = useState('')
  const [itemKeyword, setItemKeyword] = useState('')
  const [batches, setBatches] = useState<HistoricalBatchItem[]>([])
  const [loading, setLoading] = useState(false)
  const { options: categoryOptions } = useCategoryOptions()

  const loadBatches = async () => {
    const res = await listHistoricalBatches()
    setBatches(res.data)
  }

  const load = async () => {
    setLoading(true)
    try {
      const res = await listHistoricalMappings({
        platform,
        import_batch: batch,
        category_code: categoryCode,
        month,
        model_keyword: modelKeyword || undefined,
        item_keyword: itemKeyword || undefined,
        page,
        page_size: PAGE_SIZE,
      })
      setData(res.data.items)
      setTotal(res.data.total)
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { loadBatches() }, [])
  useEffect(() => { load() }, [platform, batch, categoryCode, month, modelKeyword, itemKeyword, page])

  const resetPage = () => setPage(1)

  const handleDelete = async (id: number) => {
    await deleteHistoricalMapping(id)
    message.success('已删除')
    load()
  }

  const columns: ColumnsType<HistoricalMappingItem> = [
    {
      title: '平台', dataIndex: 'platform', key: 'platform', width: 80,
      render: (v: string) => <Tag>{v}</Tag>,
    },
    { title: '商品ID', dataIndex: 'item_id', key: 'item_id', width: 150, render: (v) => v || '-' },
    { title: '标题', dataIndex: 'item_name', key: 'item_name', ellipsis: true, width: 260 },
    { title: '品牌', dataIndex: 'brand_raw', key: 'brand_raw', width: 120, render: (v, r) => v || r.brand_code_raw || '-' },
    { title: '确认型号', dataIndex: 'model_text', key: 'model_text', width: 140, render: (v) => v || <Tag color="warning">待补</Tag> },
    { title: '机型/系列', dataIndex: 'model_type', key: 'model_type', width: 130, render: (v) => v || '-' },
    {
      title: '标准型号', key: 'standard_model', width: 170,
      render: (_, r) => r.model_code ? (r.standard_model_name ? `${r.model_code} / ${r.standard_model_name}` : r.model_code) : <Tag color="warning">待补</Tag>,
    },
    { title: '品类', dataIndex: 'category_code', key: 'category_code', width: 120, render: (v, r) => v || r.category_name_raw || '-' },
    { title: '年月', dataIndex: 'month', key: 'month', width: 100 },
    { title: '周', dataIndex: 'week', key: 'week', width: 80, render: (v) => v || '-' },
    { title: '销量', dataIndex: 'sales_qty', key: 'sales_qty', width: 90, render: (v) => v ?? '-' },
    { title: '单价', dataIndex: 'price', key: 'price', width: 90, render: (v) => v ?? '-' },
    {
      title: '网址', dataIndex: 'item_url', key: 'item_url', width: 80,
      render: (v: string | null) => v ? <a href={v} target="_blank" rel="noreferrer">打开</a> : '-',
    },
    { title: '导入批次', dataIndex: 'import_batch', key: 'import_batch', width: 180, render: (v) => v || '-' },
    { title: '匹配键', dataIndex: 'match_key_type', key: 'match_key_type', width: 90 },
    { title: '更新时间', dataIndex: 'updated_at', key: 'updated_at', width: 180, render: formatDateTime },
    {
      title: '操作', key: 'action', width: 80, fixed: 'right',
      render: (_: unknown, record) => (
        <Popconfirm title="确认删除此条历史结果？" onConfirm={() => handleDelete(record.id)}>
          <Button type="link" danger size="small">删除</Button>
        </Popconfirm>
      ),
    },
  ]

  return (
    <Space direction="vertical" style={{ width: '100%' }}>
      <Space wrap>
        <Select
          placeholder="平台"
          allowClear
          style={{ width: 120 }}
          options={['jd', 'tmall', 'taobao', 'suning', 'amazon', 'shopee', 'tiktok'].map(p => ({ value: p, label: p }))}
          onChange={v => { setPlatform(v); resetPage() }}
        />
        <Select
          placeholder="导入批次"
          allowClear
          showSearch
          style={{ width: 220 }}
          options={batches.map(b => ({ value: b.batch, label: `${b.batch} (${b.count}条)` }))}
          onChange={v => { setBatch(v); resetPage() }}
        />
        <Select
          placeholder="品类"
          allowClear
          showSearch
          optionFilterProp="label"
          style={{ width: 160 }}
          options={categoryOptions}
          onChange={v => { setCategoryCode(v); resetPage() }}
        />
        <Input
          placeholder="月份 YYYY-MM"
          allowClear
          style={{ width: 140 }}
          value={month}
          onChange={e => { setMonth(e.target.value || undefined); resetPage() }}
        />
        <Input.Search
          placeholder="型号关键词"
          allowClear
          style={{ width: 180 }}
          value={modelKeyword}
          onChange={e => setModelKeyword(e.target.value)}
          onSearch={() => resetPage()}
        />
        <Input.Search
          placeholder="标题关键词"
          allowClear
          style={{ width: 220 }}
          value={itemKeyword}
          onChange={e => setItemKeyword(e.target.value)}
          onSearch={() => resetPage()}
        />
      </Space>
      <Table<HistoricalMappingItem>
        rowKey="id"
        dataSource={data}
        columns={columns}
        loading={loading}
        scroll={{ x: 1900 }}
        pagination={{
          current: page,
          pageSize: PAGE_SIZE,
          total,
          onChange: setPage,
          showTotal: t => `共 ${t} 条`,
        }}
      />
    </Space>
  )
}

// ─── 页面主体 ────────────────────────────────────────────────────
export default function HistoricalPage() {
  return (
    <Tabs
      items={[
        { key: 'import',   label: '导入历史确认结果', children: <ImportTab /> },
        { key: 'mappings', label: '历史结果管理',       children: <MappingTab /> },
      ]}
    />
  )
}
