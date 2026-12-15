import { useState } from 'react'
import { Select } from 'antd'
import { weekOptions } from '../utils/dataPeriod'

/** Shared annual/legacy selector for form fields and multi-week exports. */
export default function YearWeekSelect({ value, onChange, multiple = false, label = '周次' }: {
  value?: number | number[]
  onChange?: (value: number | number[] | undefined) => void
  multiple?: boolean
  label?: string
}) {
  const [search, setSearch] = useState('')
  const selected = Array.isArray(value) ? value : value ? [value] : []
  const options = weekOptions(selected, search)
  return <Select<number | number[]> aria-label={label} mode={multiple ? 'multiple' : undefined}
    value={value} onChange={onChange} allowClear showSearch searchValue={search} onSearch={setSearch}
    onBlur={() => setSearch('')} optionFilterProp="label" options={options}
    placeholder="全部周次（可搜索2027W01）" style={{ minWidth: multiple ? 180 : 150 }} />
}
