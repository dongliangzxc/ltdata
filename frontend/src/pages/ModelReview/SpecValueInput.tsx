import { useEffect, useMemo, useState } from 'react'
import { AutoComplete, Select, Typography } from 'antd'
import { getSpecSuggestions, type MatchMetadataSpec } from '../../services/api'
import { createSpecSearch, enumValues } from './specSuggestions'

type Props = {
  job: number; model: number; definition: Omit<MatchMetadataSpec, 'id'>
  disabled?: boolean; value?: string | null; onChange?: (value: string) => void; id?: string
}
export default function SpecValueInput({ job, model, definition, disabled, value, onChange, id }: Props) {
  const [query, setQuery] = useState('')
  const [focused, setFocused] = useState(false)
  const [options, setOptions] = useState<string[]>([])
  const [failed, setFailed] = useState(false)
  const isEnum = ['枚举型', 'enum'].includes(definition.spec_type) && Boolean(definition.spec_values)
  const search = useMemo(() => createSpecSearch(
    text => getSpecSuggestions(job, model, definition.spec_name, text).then(r => r.data.items),
    setOptions, () => setFailed(true),
  ), [job, model, definition.spec_name])
  useEffect(() => {
    setFailed(false)
    if (!isEnum && !disabled && focused) search.search(query)
    else { search.cancel(); setOptions([]) }
    return search.cancel
  }, [search, query, focused, disabled, isEnum])
  if (isEnum) {
    const multiple = !definition.single_select
    return <Select id={id} getPopupContainer={node => node.parentElement!} disabled={disabled} showSearch allowClear style={{ width: '100%' }}
      mode={multiple ? 'multiple' : undefined} optionFilterProp="label"
      value={multiple ? enumValues(value) : value || undefined}
      onChange={(next: string | string[] | undefined) => onChange?.(Array.isArray(next) ? next.join(',') : next ?? '')}
      placeholder={`搜索并选择${definition.spec_name}`}
      options={enumValues(definition.spec_values).map(v => ({ value: v, label: v }))} />
  }
  return <>
    <AutoComplete id={id} getPopupContainer={node => node.parentElement!} disabled={disabled} value={value ?? ''} style={{ width: '100%' }} allowClear
      options={options.map(v => ({ value: v }))} filterOption={false} open={focused && !disabled && options.length > 0}
      onChange={onChange} onSearch={setQuery} onSelect={() => setQuery('')}
      onDropdownVisibleChange={visible => { if (!visible) { search.cancel(); setQuery(''); setOptions([]) } }}
      onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}
      placeholder={['数值型', 'number', 'numeric'].includes(definition.spec_type) ? '输入数值，搜索已有取值' : `填写${definition.spec_name}，搜索已有取值`} />
    {failed && <Typography.Text type="secondary">提示加载失败，可继续手填。</Typography.Text>}
  </>
}
