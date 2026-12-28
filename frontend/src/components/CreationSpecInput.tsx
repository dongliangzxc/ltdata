import { useEffect, useMemo, useState } from 'react'
import { AutoComplete, Input, Typography } from 'antd'
import { DownOutlined, LoadingOutlined, PlusOutlined } from '@ant-design/icons'
import { getCreationSpecSuggestions, type MatchMetadataSpec } from '../services/api'
import { createSpecSearch, enumValues } from '../pages/ModelReview/specSuggestions'

type Props = {
  category: string
  job?: number | null
  definition: MatchMetadataSpec
  disabled: boolean
  id?: string
  value?: string
  onChange?: (value: string) => void
}

export default function CreationSpecInput({ category, job, definition, disabled, id, value, onChange }: Props) {
  const [open, setOpen] = useState(false)
  const [items, setItems] = useState<string[]>([])
  const [status, setStatus] = useState<'loading' | 'ready' | 'failed'>('loading')
  const name = definition.spec_name
  const search = useMemo(() => createSpecSearch(
    async keyword => (await getCreationSpecSuggestions({
      category_code: category, clean_job_id: job, spec_name: name, keyword,
    })).data.items,
    values => { setItems(values); setStatus('ready') }, () => setStatus('failed'),
  ), [category, job, name])

  const text = value?.trim() ?? ''
  useEffect(() => {
    if (open && !disabled) {
      search.search(text, true)
      setStatus(text.length > 200 ? 'ready' : 'loading')
    } else setItems([])
    return search.cancel
  }, [open, disabled, text, search])

  const options = items.map(item => ({ value: item, label: <span title={item}>{item}</span> }))
  if (status === 'ready' && text && !items.some(item => item.toLowerCase() === text.toLowerCase())) {
    options.push({ value: text, label: <Typography.Text style={{ color: '#1677ff' }} title={text}><PlusOutlined /> 新增「{text}」</Typography.Text> })
  }
  const choices = ['枚举型', 'enum'].includes(definition.spec_type) && enumValues(definition.spec_values)
  const outsideEnum = choices && choices.length > 0 && text &&
    !(definition.single_select ? [text] : enumValues(text)).every(part => choices.includes(part))

  return <>
    <AutoComplete id={id} style={{ width: '100%' }} disabled={disabled} value={value ?? ''}
      filterOption={false} options={options} defaultActiveFirstOption={false}
      open={open && !disabled && options.length > 0}
      onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
      onOpenChange={setOpen} onSearch={() => setOpen(true)} onSelect={() => setOpen(false)}
      onChange={onChange}>
      <Input allowClear placeholder="搜索或输入新值" suffix={open && status === 'loading' ? <LoadingOutlined /> : <DownOutlined style={{ color: '#aaa', fontSize: 12 }} />} />
    </AutoComplete>
    {open && status === 'failed' && <Typography.Text type="secondary">候选加载失败，可手填或重新点击重试。</Typography.Text>}
    {outsideEnum && <Typography.Text type="warning">超出枚举范围，保存后不会扩充枚举选项。</Typography.Text>}
  </>
}
