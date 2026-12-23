import { useEffect, useRef, useState } from 'react'
import { Alert, Form, Input, Modal, message } from 'antd'
import {
  createBrand,
  chooseModelBrand,
  type ModelBrandChoice,
  type BrandItem,
  type CreateBrandPayload,
} from '../services/api'

type CreateBrandFormValues = CreateBrandPayload & {
  alias_name?: string
}

type CreateBrandModalProps = {
  open: boolean
  onCancel: () => void
  onCreated?: (brand: BrandItem) => void
  modelCategory?: string | null
  onChosen?: (brand: ModelBrandChoice) => void
  initialBrandName?: string | null
  allowAlias?: boolean
}

const trimOrUndefined = (value?: string | null) => {
  const trimmed = (value ?? '').trim()
  return trimmed || undefined
}

export default function CreateBrandModal({
  open,
  onCancel,
  onCreated,
  initialBrandName,
  modelCategory,
  onChosen,
  allowAlias = true,
}: CreateBrandModalProps) {
  const [form] = Form.useForm<CreateBrandFormValues>()
  const [saving, setSaving] = useState(false)

  const [pending, setPending] = useState<ModelBrandChoice>()
  const submitting = useRef(false)
  const generation = useRef(0)

  useEffect(() => {
    generation.current++
    submitting.current = false
    setPending(undefined)
    setSaving(false)
    if (!open) return
    form.resetFields()
    form.setFieldsValue({
      brand_name: trimOrUndefined(initialBrandName),
      alias_name: undefined,
    })
    return () => { generation.current++ }
  }, [form, initialBrandName, modelCategory, open])

  const handleOk = async () => {
    if (submitting.current) return
    submitting.current = true
    const current = generation.current
    setSaving(true)
    try {
      const values = pending || await form.validateFields()
      if (current !== generation.current) return
      const payload: CreateBrandPayload = {
        brand_code: values.brand_code.trim(),
        brand_name: trimOrUndefined(values.brand_name) ?? null,
        alias_name: allowAlias && 'alias_name' in values ? trimOrUndefined(values.alias_name) ?? null : null,
      }
      if (modelCategory) {
        const { data } = await chooseModelBrand({
          ...payload, category_code: modelCategory, confirm_brand_id: pending?.brand_id,
        })
        if (current !== generation.current) return
        if (data.action === 'confirm') {
          setPending(data)
          return
        }
        message.success(data.action === 'created' ? '品牌创建成功' :
          data.action === 'linked' ? '已关联并选用品牌' : '已选用本品类的已有品牌')
        onChosen?.(data)
      } else {
        const { data } = await createBrand(payload)
        if (current !== generation.current) return
        message.success('品牌创建成功')
        onCreated?.(data)
      }
      form.resetFields()
    } catch {
      // Form and the API interceptor display validation and request errors.
    } finally {
      if (current === generation.current) {
        submitting.current = false
        setSaving(false)
      }
    }
  }

  return (
    <Modal
      title={pending ? '关联已有品牌' : '新建品牌'}
      open={open}
      onOk={handleOk}
      confirmLoading={saving}
      onCancel={() => { if (!submitting.current) { form.resetFields(); onCancel() } }}
      closable={!saving}
      cancelButtonProps={{ disabled: saving }}
      okText={pending ? '关联并选用' : '创建'}
      cancelText="取消"
      destroyOnClose
    >
      {pending && (
        <Alert
          type="info"
          showIcon
          message={<>品牌码 <strong>{pending.brand_code}</strong> 已存在，是否关联到「{pending.category_name}」？</>}
          description={
            <>
              <div>已有品牌名称：{pending.brand_name || pending.brand_code}</div>
              <div>将保留原名称、别名和其他品类。确认后立即生效，取消新建型号也会保留关联。</div>
            </>
          }
        />
      )}
      <Form form={form} disabled={saving} layout="vertical" hidden={!!pending} style={{ marginTop: 8 }}>
        <Form.Item
          label="品牌码"
          name="brand_code"
          rules={[
            { required: true, whitespace: true, message: '请输入品牌码' },
            {
              validator: (_, value: string | undefined) => {
                const trimmed = (value ?? '').trim()
                if (!trimmed) return Promise.resolve()
                if (/^-+$/.test(trimmed)) return Promise.reject(new Error('品牌码不能为占位符'))
                return Promise.resolve()
              },
            },
          ]}
        >
          <Input placeholder="如 DJI / SONY / apple" autoFocus />
        </Form.Item>
        <Form.Item label="品牌名称" name="brand_name">
          <Input placeholder="如 大疆 / 索尼 / Apple" />
        </Form.Item>
        {allowAlias && (
          <>
            <Alert
              type="info"
              showIcon
              style={{ marginBottom: 12 }}
              message="品牌别名选填；如果创建失败，不影响品牌创建，可后续在品牌管理页补充。"
            />
            <Form.Item label="品牌别名" name="alias_name">
              <Input placeholder="如 Sony / SONY INC / 索尼" />
            </Form.Item>
          </>
        )}
      </Form>
    </Modal>
  )
}
