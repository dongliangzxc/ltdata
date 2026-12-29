import { useState } from 'react'
import { Alert, Button, Input, InputNumber, Popover, Select, Space, Table, Typography } from 'antd'
import { FilterOutlined, ReloadOutlined } from '@ant-design/icons'
import { useRequest } from 'ahooks'
import type { CategoryOption } from '../../hooks/useCategoryOptions'
import api from '../../services/api'
import { changeText, invalidRange, linkHref, type Ranges } from './linkCheck.mjs'

interface LinkRow {
  id: number
  item_url: string
  item_name: string | null
  platform: string
  country_code: string | null
  brand: string
  sales: [number, number | null, number | null, number | null]
  change_pct: number | null
}

interface LinkResult {
  months: number[]
  total: number
  sales_qty: number
  rows: LinkRow[]
}

interface Filters {
  month?: number
  category_code?: string
  platform?: string
  brand?: string
  sort: string
  ranges: Ranges
  page: number
  page_size: number
}

const defaults: Filters = { sort: 'sales_desc', ranges: {}, page: 1, page_size: 20 }
const sorts = [
  { value: 'sales_desc', label: '本月销量从高到低' },
  { value: 'sales_asc', label: '本月销量从低到高' },
  { value: 'change_desc', label: '销量环比从高到低' },
  { value: 'change_asc', label: '销量环比从低到高' },
  { value: 'brand_asc', label: '品牌名称升序' },
  { value: 'brand_desc', label: '品牌名称降序' },
]

function AdvancedFilters({ value, onChange }: { value: Ranges; onChange: (ranges: Ranges) => void }) {
  const [open, setOpen] = useState(false)
  const [draft, setDraft] = useState<Ranges>({})
  const error = invalidRange(draft)
  const applied = Object.values(value).some(n => n != null)
  const apply = (next: Ranges) => {
    onChange(next)
    setOpen(false)
  }
  const input = (key: keyof Ranges, label: string) => (
    <InputNumber aria-label={label} placeholder={label.slice(-2)} style={{ width: 120 }}
      precision={key.startsWith('sales') ? 0 : 2}
      value={draft[key] ?? null} onChange={n => setDraft({ ...draft, [key]: n ?? undefined })} />
  )
  return (
    <Popover trigger="click" placement="bottomRight" open={open}
      onOpenChange={next => { if (next) setDraft(value); setOpen(next) }}
      content={<Space direction="vertical" size={10}>
        <div>本月销量</div>
        <Space>{input('sales_min', '销量下限')}至{input('sales_max', '销量上限')}</Space>
        <div>销量环比（%）</div>
        <Space>{input('change_min', '环比下限')}至{input('change_max', '环比上限')}</Space>
        {error && <Typography.Text type="danger">{error}</Typography.Text>}
        <Space>
          <Button onClick={() => apply({})}>清空</Button>
          <Button type="primary" disabled={!!error} onClick={() => apply(draft)}>应用</Button>
        </Space>
      </Space>}>
      <Button icon={<FilterOutlined />} type={applied ? 'primary' : 'default'}>高级筛选{applied && '（已应用）'}</Button>
    </Popover>
  )
}

function ProductLink({ row }: { row: LinkRow }) {
  const href = linkHref(row.item_url)
  return <>
    {row.item_name && <Typography.Text ellipsis={{ tooltip: true }} style={{ display: 'block' }}>{row.item_name}</Typography.Text>}
    <div style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }} title={row.item_url}>
      {href ? <a href={href} target="_blank" rel="noopener noreferrer">{row.item_url}</a> : row.item_url}
    </div>
  </>
}

interface Props {
  active: boolean
  categories: CategoryOption[]
  formatPlatform: (value: string) => string
  formatMonth: (month: number) => string
}

export default function LinkCheckTab({ active, categories, formatPlatform, formatMonth }: Props) {
  const [filters, setFilters] = useState(defaults)
  const [keyword, setKeyword] = useState('')
  const update = (patch: Partial<Filters>) => setFilters(prev => ({ ...prev, page: 1, ...patch }))
  const options = useRequest(
    () => api.get<{ months: number[]; platforms: string[] }>('/dispatch/link-check/options').then(r => r.data),
    { ready: active },
  )
  const months = options.data?.months ?? []
  const month = filters.month && months.includes(filters.month) ? filters.month : months[0]
  const { ranges, ...params } = filters
  const result = useRequest(
    () => api.get<LinkResult>('/dispatch/link-check', { params: { ...params, ...ranges, month } }).then(r => r.data),
    {
      // Only the options request listens to tab activation. Its completion triggers one comparison.
      ready: !!month && !options.loading && !options.error,
      refreshDeps: [filters, month],
      onSuccess: response => {
        if (filters.page > 1 && !response.rows.length) update({ page: 1 })
      },
    },
  )
  const loading = options.loading || result.loading
  const failed = options.error || result.error
  const data = !failed && !loading && month ? result.data : undefined
  return (
    <>
      <Space wrap style={{ marginBottom: 14 }}>
        <Select aria-label="链接月份" showSearch optionFilterProp="label" placeholder="月份" style={{ width: 126 }}
          value={month} options={months.map(value => ({ value, label: formatMonth(value) }))}
          onChange={value => update({ month: value })} />
        <Select aria-label="链接品类" allowClear showSearch optionFilterProp="label" placeholder="全部品类"
          style={{ width: 170 }} options={categories} value={filters.category_code}
          onChange={value => update({ category_code: value })} />
        <Select aria-label="链接平台" allowClear showSearch optionFilterProp="label" placeholder="全部平台"
          style={{ width: 132 }} value={filters.platform} onChange={value => update({ platform: value })}
          options={options.data?.platforms.map(value => ({ value, label: formatPlatform(value) }))} />
        <Select aria-label="链接排序" style={{ width: 174 }} options={sorts} value={filters.sort}
          onChange={value => update({ sort: value })} />
        <Input.Search placeholder="搜索品牌名称" allowClear maxLength={200} value={keyword} style={{ width: 200 }}
          onChange={e => setKeyword(e.target.value)} onSearch={value => update({ brand: value.trim() })} />
        <AdvancedFilters value={ranges} onChange={value => update({ ranges: value })} />
        <Button onClick={() => { setKeyword(''); setFilters(defaults) }}>重置</Button>
        <Button icon={<ReloadOutlined />} onClick={options.refresh} loading={options.loading}>刷新</Button>
      </Space>
      {failed && !loading ? <Alert type="error" showIcon message="链接核对加载失败，请刷新重试" />
        : !month && !loading ? <Alert type="info" showIcon message="暂无已分发的月度商品链接" />
        : <>
          <div style={{ display: 'flex', flexWrap: 'wrap', gap: 24, alignItems: 'baseline', marginBottom: 12 }}>
            <span>商品数 <Typography.Text strong>{data?.total.toLocaleString() ?? '—'}</Typography.Text></span>
            <span>本月销量 <Typography.Text strong>{data?.sales_qty.toLocaleString() ?? '—'}</Typography.Text></span>
            <Typography.Text type="secondary">按平台、国家和完整链接汇总，跨品类的同一原始行只计一次。历史月无记录显示“—”。</Typography.Text>
          </div>
          <Table<LinkRow> rowKey="id" size="small" loading={loading} scroll={{ x: 1100 }}
            tableLayout="fixed" dataSource={data?.rows ?? []} locale={{ emptyText: '没有符合筛选条件的商品链接' }}
            pagination={{
              current: filters.page, pageSize: filters.page_size, total: data?.total ?? 0,
              locale: { items_per_page: '条/页' }, showSizeChanger: true, pageSizeOptions: [10, 20, 50, 100],
              onChange: (page, size) => update({ page: size === filters.page_size ? page : 1, page_size: size }),
            }}
            columns={[
              { title: '商品链接', render: (_, row) => <ProductLink row={row} /> },
              { title: '平台', width: 115, dataIndex: 'platform', render: (value, row) =>
                [formatPlatform(value), row.country_code].filter(Boolean).join(' · ') },
              { title: '品牌', width: 135, dataIndex: 'brand', ellipsis: true, render: v => v || '—' },
              ...['本月销量', '前1月销量', '前2月销量', '前3月销量'].map((title, index) => ({
                key: title, width: 108, align: 'right' as const,
                title: <>{title}<div style={{ fontWeight: 400, fontSize: 12 }}>{data && formatMonth(data.months[index])}</div></>,
                render: (_: unknown, row: LinkRow) => row.sales[index]?.toLocaleString() ?? '—',
              })),
              { title: '销量环比', width: 120, align: 'right', render: (_, row) =>
                <Typography.Text type={row.change_pct == null ? 'secondary' : undefined}>
                  {changeText(row.sales[0], row.sales[1], row.change_pct)}
                </Typography.Text> },
            ]} />
        </>}
    </>
  )
}
