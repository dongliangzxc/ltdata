import { useState } from 'react'
import { Button, Input, Select, Space, Tag } from 'antd'
import { changeField, fieldLabels, searchFields, type ProductField, type ProductFilters, type SearchMode } from '../utils/productSearch'

interface Props {
  mode: SearchMode
  values: ProductFilters
  onChange: (next: ProductFilters) => void
}

function label(field: ProductField, mode: SearchMode) {
  return field === 'item_name' && mode === 'brand' ? '宝贝名称' : fieldLabels[field]
}

export function ProductSearch({ mode, values, onChange }: Props) {
  const [field, setField] = useState<ProductField>('item_name')
  const [edit, setEdit] = useState<{ values: ProductFilters; text: string }>()
  const draft = edit?.values === values ? edit.text : undefined
  const setDraft = (text?: string) => setEdit(text === undefined ? undefined : { values, text })
  const input = draft ?? values[field] ?? ''
  const reason = field === 'reason_keyword'
  const split = !reason && mode !== 'brand'
  const submit = (value: string) => {
    setDraft(undefined)
    const next = changeField(values, field, value, mode)
    if (values[field] !== next[field]) onChange(next)
  }
  return (
    <Space.Compact className="product-search">
      <Select<ProductField>
        aria-label="筛选字段"
        value={field}
        style={{ width: 112 }}
        options={searchFields[mode].map(value => ({ value, label: label(value, mode) }))}
        onChange={next => {
          if (draft !== undefined) submit(draft)
          setField(next)
        }}
      />
      <Input.Search
        aria-label={reason ? '过滤原因关键词' : label(field, mode) + '关键词'}
        placeholder={reason ? '输入过滤原因关键词' : field === 'item_name' ? '搜索宝贝名称' : '搜索' + fieldLabels[field]}
        title={split ? '切换字段可叠加筛选。同一字段用空格、换行、逗号、分号或顿号分隔，匹配任一条件' : '按整段关键词搜索，可与其他字段同时筛选'}
        maxLength={reason ? 500 : undefined}
        allowClear
        style={{ width: 202 }}
        value={input}
        onChange={e => {
          if (reason && !e.target.value) submit('')
          else setDraft(e.target.value)
        }}
        onPaste={e => {
          const text = e.clipboardData.getData('text')
          if (!split || !/[\r\n\t]/.test(text)) return
          e.preventDefault()
          const target = e.target as HTMLInputElement
          const start = target.selectionStart ?? input.length
          const end = target.selectionEnd ?? start
          setDraft(input.slice(0, start) + text.replace(/\s+/g, ' ') + input.slice(end))
        }}
        onSearch={submit}
      />
    </Space.Compact>
  )
}

export function ProductSearchTags({ mode, values, onChange }: Props) {
  const active = searchFields[mode].filter(field => values[field])
  if (!active.length) return null
  return (
    <Space wrap size={[6, 6]} style={{ marginBottom: 12 }} aria-label="已生效的搜索条件">
      <span style={{ fontSize: 13, color: '#595959' }}>同时满足</span>
      {active.map(field => (
        <Tag key={field} color="blue" closable style={{ margin: 0 }}
          onClose={e => { e.preventDefault(); onChange(changeField(values, field, '', mode)) }}>
          <span title={values[field]} style={{ display: 'inline-block', maxWidth: 260, verticalAlign: 'bottom', overflow: 'hidden', textOverflow: 'ellipsis' }}>
            {label(field, mode)}：{values[field]}
          </span>
        </Tag>
      ))}
      <Button type="link" size="small" onClick={() => onChange({})}>清空搜索</Button>
    </Space>
  )
}
