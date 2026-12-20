import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Alert, Button, Col, Divider, Form, Input, InputNumber,
  Modal, Row, Select, Typography, Radio, Spin,
} from 'antd'
import { PlusOutlined } from '@ant-design/icons'
import { useRequest } from 'ahooks'
import {
  createModel,
  listModelExtraFields,
  listMetadata,
  type BrandItem,
  type CreateModelPayload,
  type MatchMetadataSpec,
  type ModelExtraField,
  type ModelItem,
  type ModelSpecPayload,
} from '../services/api'
import CreateBrandModal from './CreateBrandModal'
import HoverZoomImage from './HoverZoomImage'
import { loadAllBrandOptions } from '../utils/brandOptions'
import { loadCategoryMetadata } from '../utils/categoryMetadata.mjs'

const { Text } = Typography

type CreateModelFormValues = {
  brand_code: string
  model_code: string
  category_code?: string | null
  model_name?: string | null
  status?: string
  launch_year?: number | null
  launch_month?: number | null
  launch_week?: number | null
  launch_price?: number | null
  url?: string | null
  operator?: string | null
  spec_values?: Record<string, string | undefined>
  extra_values?: Record<string, string | undefined>
}

type CategoryOption = {
  value: string
  label: string
}

type CreateModelModalProps = {
  open: boolean
  onCancel: () => void
  onCreated?: (model: ModelItem) => void
  defaultCategoryCode?: string | null
  defaultCategoryName?: string | null
  categoryOptions?: CategoryOption[]
  brandSuggestion?: string | null
  productImage?: string | null
  productName?: string | null
  productBrand?: string | null
  productUrl?: string | null
  allowDeferredSpecs?: boolean
}

const trimOrNull = (value?: string | null) => {
  const trimmed = (value ?? '').trim()
  return trimmed || null
}

export default function CreateModelModal({
  open,
  onCancel,
  onCreated,
  defaultCategoryCode,
  defaultCategoryName,
  categoryOptions = [],
  brandSuggestion,
  productImage,
  productName,
  productBrand,
  productUrl,
  allowDeferredSpecs = false,
}: CreateModelModalProps) {
  const [form] = Form.useForm<CreateModelFormValues>()
  const [brands, setBrands] = useState<BrandItem[]>([])
  const [brandsLoading, setBrandsLoading] = useState(false)
  const brandSearchSeqRef = useRef(0)
  const brandScopeRef = useRef(0)
  const [newBrands, setNewBrands] = useState<BrandItem[]>([])
  const [brandKeyword, setBrandKeyword] = useState('')
  const [saving, setSaving] = useState(false)
  const [fillSpecsNow, setFillSpecsNow] = useState(true)
  const deferSpecs = allowDeferredSpecs && !fillSpecsNow
  const [brandModalOpen, setBrandModalOpen] = useState(false)
  const [metadataState, setMetadataState] = useState<{
    category: string | null; fields: MatchMetadataSpec[]; loading: boolean; error: boolean
  }>({ category: null, fields: [], loading: false, error: false })
  const [metadataRetry, setMetadataRetry] = useState(0)
  const metadataSeqRef = useRef(0)
  const hasProductPreview = Boolean(productImage)

  const { data: extraFieldsData } = useRequest(() => listModelExtraFields().then(r => r.data))
  const extraFieldsByCategory = useMemo(() => {
    const map: Record<string, ModelExtraField[]> = {}
    for (const f of extraFieldsData ?? []) {
      if (!map[f.category_code]) map[f.category_code] = []
      map[f.category_code].push(f)
    }
    return map
  }, [extraFieldsData])

  const categoryCode = Form.useWatch('category_code', form)
  const selectedCategoryCode = defaultCategoryCode || categoryCode || null
  // 新品牌在型号保存后才会关联品类，保存前仅在本次弹窗的当前品类中可选。
  const brandOptions = useMemo(() => {
    const keyword = brandKeyword.trim().toLowerCase()
    const local = newBrands.filter(brand =>
      !brands.some(item => item.brand_code === brand.brand_code) &&
      [brand.brand_name, brand.brand_code].some(value => value?.toLowerCase().includes(keyword))
    )
    return [...local, ...brands].map(brand => ({
      value: brand.brand_code,
      label: brand.brand_name || brand.brand_code,
      title: brand.brand_code,
      brand,
    }))
  }, [brands, newBrands, brandKeyword])
  const [selectedBrand, setSelectedBrand] = useState<BrandItem>()
  const selectedExtraFields = useMemo(
    () => (selectedCategoryCode ? extraFieldsByCategory[selectedCategoryCode] ?? [] : []),
    [selectedCategoryCode, extraFieldsByCategory]
  )
  const metadataCurrent = metadataState.category === selectedCategoryCode
  const metadataSpecs = metadataCurrent ? metadataState.fields : []
  const metadataReady = !selectedCategoryCode || (metadataCurrent && !metadataState.loading && !metadataState.error)

  useEffect(() => {
    const seq = ++metadataSeqRef.current
    form.resetFields([['spec_values']])
    setMetadataState({ category: selectedCategoryCode, fields: [], loading: Boolean(open && selectedCategoryCode), error: false })
    if (open && selectedCategoryCode) {
      const isCurrent = () => seq === metadataSeqRef.current
      void loadCategoryMetadata(selectedCategoryCode, params => listMetadata(params).then(r => r.data), isCurrent)
        .then(fields => {
          if (fields && isCurrent()) setMetadataState({ category: selectedCategoryCode, fields, loading: false, error: false })
        })
        .catch(() => {
          if (isCurrent()) setMetadataState({ category: selectedCategoryCode, fields: [], loading: false, error: true })
        })
    }
    return () => { metadataSeqRef.current += 1 }
  }, [open, selectedCategoryCode, metadataRetry, form])

  const requiredSpecs = useMemo(
    () => metadataSpecs.filter(spec => spec.required),
    [metadataSpecs]
  )
  const optionalSpecs = useMemo(
    () => metadataSpecs.filter(spec => !spec.required),
    [metadataSpecs]
  )

  const loadBrands = useCallback(async (keyword?: string) => {
    if (!open || !selectedCategoryCode) return
    const searchSeq = ++brandSearchSeqRef.current
    const isCurrent = () => searchSeq === brandSearchSeqRef.current
    setBrandKeyword(keyword ?? '')
    setBrands([])
    setBrandsLoading(true)
    try {
      const results = await loadAllBrandOptions(selectedCategoryCode, keyword, isCurrent)
      if (results && isCurrent()) setBrands(results)
    } catch {
      // handled by interceptor; do not display incomplete pages as complete results
    } finally {
      if (isCurrent()) setBrandsLoading(false)
    }
  }, [open, selectedCategoryCode])

  useEffect(() => {
    if (!open) return
    form.resetFields()
    setFillSpecsNow(true)
    form.setFieldsValue({ status: 'active', spec_values: {}, extra_values: {} })
  }, [form, open])

  useEffect(() => {
    setBrandModalOpen(false)
    setSelectedBrand(undefined)
    setNewBrands([])
    setBrands([])
    setBrandsLoading(false)
    if (open) {
      form.resetFields(['brand_code'])
      void loadBrands()
    }
    return () => {
      brandSearchSeqRef.current += 1
      brandScopeRef.current += 1
    }
  }, [form, open, loadBrands])

  const brandScope = brandScopeRef.current
  const handleCreatedBrand = (brand: BrandItem) => {
    if (brandScope !== brandScopeRef.current) return
    setNewBrands(prev => [brand, ...prev])
    setSelectedBrand(brand)
    void loadBrands()
    form.setFieldsValue({ brand_code: brand.brand_code })
    setBrandModalOpen(false)
  }

  const handleOk = async () => {
    if (!deferSpecs && !metadataReady) return
    const metadataSeq = metadataSeqRef.current
    let values: CreateModelFormValues
    try {
      values = await form.validateFields()
    } catch {
      // Form displays field errors; validation failure is not an unhandled promise.
      return
    }
    if (metadataSeq !== metadataSeqRef.current) return
    setSaving(true)
    try {
      const specs: ModelSpecPayload[] = (deferSpecs ? [] : metadataSpecs)
        .map(spec => ({ spec_name: spec.spec_name, spec_value: trimOrNull(values.spec_values?.[spec.spec_name]) }))
        .filter(spec => spec.spec_value)

      const selectedCategoryCode = defaultCategoryCode || values.category_code || null
      if (!selectedCategoryCode || selectedBrand?.brand_code !== values.brand_code) return
      const payload: CreateModelPayload = {
        brand_code: values.brand_code,
        brand_name: selectedBrand.brand_name,
        model_code: (values.model_code ?? '').trim() || null,
        model_name: trimOrNull(values.model_name),
        category_code: selectedCategoryCode,
        launch_year: values.launch_year ?? null,
        launch_month: values.launch_month ?? null,
        launch_week: values.launch_week ?? null,
        launch_price: values.launch_price ?? null,
        url: trimOrNull(values.url),
        series: trimOrNull(values.extra_values?.series),
        operator: trimOrNull(values.operator),
        status: values.status || 'active',
        specs,
      }
      const res = await createModel(payload)
      onCreated?.(res.data)
      form.resetFields()
    } catch {
      // API interceptor displays the failure; keep entered values for correction/retry.
    } finally {
      setSaving(false)
    }
  }

  return (
    <>
      <Modal
        title="新建型号"
        open={open}
        onOk={handleOk}
        confirmLoading={saving}
        okButtonProps={{ disabled: !deferSpecs && !metadataReady }}
        onCancel={() => { form.resetFields(); onCancel() }}
        okText={deferSpecs ? '仅保存型号' : '创建'}
        cancelText="取消"
        width={hasProductPreview ? 960 : 720}
        style={hasProductPreview ? { top: 24 } : undefined}
        maskClosable={false}
        destroyOnClose
      >
        <Row gutter={24} wrap={false} align="top">
          <Col
            flex="auto"
            style={{
              minWidth: 0,
              maxHeight: hasProductPreview ? 'calc(100dvh - 160px)' : undefined,
              overflowY: hasProductPreview ? 'auto' : undefined,
              overscrollBehavior: hasProductPreview ? 'contain' : undefined,
            }}
          >
            <Form form={form} layout="vertical" style={{ marginTop: 8 }}>
          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>基础信息</Divider>
          <Row gutter={12}>
            <Col span={12}>
              {defaultCategoryCode ? (
                <Form.Item label="品类">
                  <Input value={defaultCategoryName || defaultCategoryCode} disabled />
                </Form.Item>
              ) : (
                <Form.Item label="品类" name="category_code">
                  <Select
                    disabled={saving}
                    allowClear
                    showSearch
                    placeholder="请选择品类"
                    options={categoryOptions}
                    filterOption={(input, option) => String(option?.label ?? '').toLowerCase().includes(input.toLowerCase())}
                  />
                </Form.Item>
              )}
            </Col>
            <Col span={12}>
              <Form.Item label="状态" name="status" initialValue="active">
                <Select options={[{ value: 'active', label: '启用' }, { value: 'inactive', label: '停用' }]} />
              </Form.Item>
            </Col>
          </Row>

          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>品牌信息</Divider>
          {brandSuggestion && (
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              message={`当前商品原始品牌：${brandSuggestion}。可作为品牌名称参考，但不会自动生成品牌码。`}
            />
          )}
          <Row gutter={12} align="bottom">
            <Col flex="auto">
              <Form.Item label="品牌" name="brand_code" rules={[{ required: true, message: '请先选择或新建品牌' }]}>
                <Select
                  showSearch
                  allowClear
                  disabled={!selectedCategoryCode || saving}
                  placeholder={selectedCategoryCode ? '请选择品牌' : '请先选择品类'}
                  options={brandOptions}
                  onChange={(_, option) => setSelectedBrand(Array.isArray(option) ? undefined : option?.brand)}
                  loading={brandsLoading}
                  filterOption={false}
                  onSearch={loadBrands}
                />
              </Form.Item>
            </Col>
            <Col>
              <Form.Item label=" ">
                <Button disabled={!selectedCategoryCode || saving} icon={<PlusOutlined />} onClick={() => setBrandModalOpen(true)}>
                  新建品牌
                </Button>
              </Form.Item>
            </Col>
          </Row>

          {selectedExtraFields.length > 0 && (
            <>
              <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>品类扩展字段</Divider>
              <Row gutter={12}>
                {selectedExtraFields.map(field => (
                  <Col span={12} key={field.id}>
                    <Form.Item
                      label={field.field_label}
                      name={['extra_values', field.field_key]}
                      preserve={false}
                      rules={field.required ? [{ required: true, message: `请填写${field.field_label}` }] : []}
                    >
                      <Input placeholder={`请填写${field.field_label}`} />
                    </Form.Item>
                  </Col>
                ))}
              </Row>
            </>
          )}

          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>型号信息</Divider>
          <Row gutter={12}>
            <Col span={12}>
              <Form.Item label="型号码" name="model_code">
                <Input placeholder="可留空（存空值）" />
              </Form.Item>
            </Col>
            <Col span={12}>
              <Form.Item label="型号名称" name="model_name">
                <Input placeholder="如 Osmo Action 4" />
              </Form.Item>
            </Col>
          </Row>

          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>品类属性 / 品类字段要求</Divider>
          {allowDeferredSpecs && <div style={{ marginBottom: 12 }}>
            <Radio.Group
              aria-label="新建型号填写方式"
              optionType="button"
              value={fillSpecsNow}
              disabled={saving}
              onChange={event => setFillSpecsNow(event.target.value)}
              options={[
                { label: '补型号并补属性', value: true },
                { label: '只补型号', value: false },
              ]}
            />
            {deferSpecs && <div><Text type="secondary">可以先只保存型号基础信息，导出核对后再补属性。</Text></div>}
          </div>}
          {!deferSpecs && <>
          {!selectedCategoryCode ? (
            <Text type="secondary">请先选择品类，再填写对应规格属性。</Text>
          ) : !metadataCurrent || metadataState.loading ? (
            <Spin tip="正在加载品类字段定义…"><div style={{ minHeight: 64 }} /></Spin>
          ) : metadataState.error ? (
            <Alert type="error" showIcon message="品类字段定义加载失败，请重试后创建。"
              action={<Button size="small" onClick={() => setMetadataRetry(value => value + 1)}>重新加载字段</Button>} />
          ) : metadataSpecs.length === 0 ? (
            <Text type="secondary">当前品类没有配置规格字段，可填写基础信息后创建。</Text>
          ) : (
            <>
              <Text type="secondary" style={{ fontSize: 12 }}>必填</Text>
              {requiredSpecs.length === 0 ? (
                <div style={{ marginTop: 4, marginBottom: 12 }}>
                  <Text type="secondary">当前品类无必填规格属性。</Text>
                </div>
              ) : (
                <Row gutter={12} style={{ marginTop: 4 }}>
                  {requiredSpecs.map(spec => (
                    <Col span={12} key={`${selectedCategoryCode}:${spec.id}`}>
                      <Form.Item
                        label={spec.spec_name}
                        name={['spec_values', spec.spec_name]}
                        preserve={false}
                        rules={[{ required: true, whitespace: true, message: `请填写${spec.spec_name}` }]}
                      >
                        <Input placeholder={`请填写${spec.spec_name}`} />
                      </Form.Item>
                    </Col>
                  ))}
                </Row>
              )}
              <Text type="secondary" style={{ fontSize: 12 }}>选填</Text>
              {optionalSpecs.length === 0 ? (
                <div style={{ marginTop: 4, marginBottom: 12 }}>
                  <Text type="secondary">当前品类无选填规格属性。</Text>
                </div>
              ) : (
                <Row gutter={12} style={{ marginTop: 4 }}>
                  {optionalSpecs.map(spec => (
                    <Col span={12} key={`${selectedCategoryCode}:${spec.id}`}>
                      <Form.Item label={spec.spec_name} name={['spec_values', spec.spec_name]} preserve={false}>
                        <Input placeholder="不填写也可创建" />
                      </Form.Item>
                    </Col>
                  ))}
                </Row>
              )}
            </>
          )}

          </>}
          <Divider orientation="left" plain style={{ fontSize: 13, color: '#666' }}>上市信息</Divider>
          <Row gutter={12}>
            <Col span={6}><Form.Item label="上市年" name="launch_year"><InputNumber style={{ width: '100%' }} min={2000} max={2099} /></Form.Item></Col>
            <Col span={6}><Form.Item label="上市月" name="launch_month"><InputNumber style={{ width: '100%' }} min={1} max={12} /></Form.Item></Col>
            <Col span={6}><Form.Item label="上市周" name="launch_week"><InputNumber style={{ width: '100%' }} min={1} max={53} /></Form.Item></Col>
            <Col span={6}><Form.Item label="上市价格" name="launch_price"><InputNumber style={{ width: '100%' }} min={0} precision={2} prefix="¥" /></Form.Item></Col>
          </Row>
          <Form.Item label="网址" name="url"><Input placeholder="https://..." /></Form.Item>
          <Form.Item label="操作人" name="operator"><Input placeholder="操作者" /></Form.Item>
            </Form>
          </Col>
          {hasProductPreview && (
            <Col
              flex="0 0 300px"
              style={{ maxHeight: 'calc(100dvh - 160px)', overflowY: 'auto', overscrollBehavior: 'contain' }}
            >
              <div style={{ paddingTop: 8 }}>
                <Text type="secondary" style={{ fontSize: 12 }}>商品图片</Text>
                <div style={{ display: 'flex', justifyContent: 'center', marginTop: 6 }}>
                  <HoverZoomImage src={productImage ?? ''} width={280} height={280} zoomSize={420} />
                </div>
                <Text type="secondary" style={{ display: 'block', marginTop: 6, fontSize: 12 }}>
                  悬停图片可局部放大，点击可查看大图
                </Text>
                <a href={productImage ?? undefined} target="_blank" rel="noreferrer" style={{ display: 'inline-block', marginTop: 4 }}>
                  新窗口打开原图
                </a>
                {productName && (
                  <Text strong style={{ display: 'block', marginTop: 10 }}>{productName}</Text>
                )}
                {productBrand && (
                  <Text type="secondary" style={{ display: 'block', marginTop: 4, fontSize: 12 }}>
                    原始品牌：{productBrand}
                  </Text>
                )}
                {productUrl && (
                  <a href={productUrl} target="_blank" rel="noreferrer" style={{ display: 'inline-block', marginTop: 6 }}>
                    打开商品链接
                  </a>
                )}
              </div>
            </Col>
          )}
        </Row>
      </Modal>

      <CreateBrandModal
        open={brandModalOpen}
        initialBrandName={brandSuggestion}
        onCancel={() => setBrandModalOpen(false)}
        onCreated={handleCreatedBrand}
      />
    </>
  )
}
