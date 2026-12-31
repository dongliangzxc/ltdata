import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Empty, Input, Modal, Popconfirm, Select, Space, Spin, Tooltip, message } from 'antd'
import {
  ArrowLeftOutlined, ArrowRightOutlined, CopyOutlined, DeleteOutlined, DownloadOutlined,
  HolderOutlined, PlusOutlined, SaveOutlined, SwapOutlined, TableOutlined,
} from '@ant-design/icons'
import api from '../../services/api'
import { assign, formatted, initial, validate, type Design, type Options, type Preview, type Sheet, type Template } from './design'
import './monthly.css'

const base = '/monthly-reports'
const choices = (names: string[]) => names.map(value => ({ value, label: value }))
const monthName = (v: number) => String(v).slice(0, 4) + '-' + String(v).slice(4)
type Category = { code: string; name: string }
type Snapshot = { warnings?: string[]; market?: string; id: string; sheets: Preview[] }

function PreviewTable({ sheet }: { sheet: Preview }) {
  const [page, setPage] = useState(0)
  const n = sheet.rows.length - 1
  const from = page * 50
  const rows = sheet.rows.slice(from, Math.min(n, from + 50))
  return <>
    <div className="mr-scroll">
      <table>
        <thead><tr>{sheet.headers.map((h,i) => <th key={i}>{h}</th>)}</tr></thead>
        <tbody>{[...rows, sheet.rows[n]].map(([name,...values], i) =>
          <tr key={i}><th>{name}</th>{values.map((v,j) => <td key={j}>{formatted(v, sheet.metrics[j])}</td>)}</tr>)}</tbody>
      </table>
    </div>
    {n > 50 && <Space>
      <Button disabled={!page} onClick={() => setPage(page - 1)}>上一页</Button>
      {from + 1}–{from + rows.length} / {n}
      <Button disabled={from + 50 >= n} onClick={() => setPage(page + 1)}>下一页</Button>
    </Space>}
  </>
}

function Designer({ category, setDirty }: { category: Category; setDirty: (d: boolean) => void }) {
  const url = base + '/' + encodeURIComponent(category.code)
  const [options, setOptions] = useState<Options>()
  const [failed, setFailed] = useState(false)
  const [month, setMonth] = useState<number>()
  const [design, setDesign] = useState(initial)
  const [active, setActive] = useState(0)
  const [template, setTemplate] = useState<Template>()
  const [saving, setSaving] = useState(false)
  const [dialog, setDialog] = useState<{ name: string; copy: boolean }>()
  const [snapshot, setSnapshot] = useState<Snapshot>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [search, setSearch] = useState('')
  const [drag, setDrag] = useState('')
  const sequence = useRef(0)
  const mounted = useRef(false)
  const { sheets } = design
  const current = sheets[active]
  const dirty = JSON.stringify(design) !== JSON.stringify(template?.design ?? initial())

  useEffect(() => {
    mounted.current = true
    let live = true
    api.get<Options>(url + '/options').then(({ data }) => {
      if (!live) return
      setOptions(data)
      setMonth(data.months[0])
    }).catch(() => { if (live) setFailed(true) })
    return () => { mounted.current = false; live = false; sequence.current++ }
  }, [url])
  useEffect(() => { setDirty(dirty) }, [dirty, setDirty])

  function invalidate() {
    sequence.current++
    setBusy(false)
    setSnapshot(undefined)
    setError('')
  }
  function change(p: Partial<Design>) {
    invalidate()
    setDesign({ ...design, ...p })
  }
  function edit(p: Partial<Sheet>) {
    change({ sheets: sheets.map((s,i) => i === active ? { ...s, ...p } : s) })
  }
  function load(t?: Template) {
    if (dirty && !window.confirm('放弃当前未保存的模板修改？')) return
    invalidate()
    setTemplate(t)
    setDesign(t?.design ?? initial())
    setActive(0)
  }
  function add(copy: boolean) {
    let n = sheets.length + 1
    while (sheets.some(s => s.name === '工作表' + n)) n++
    change({ sheets: [...sheets, { ...(copy ? current : initial().sheets[0]), name: '工作表' + n }] })
    setActive(sheets.length)
  }
  function move(step: number) {
    const next = [...sheets]
    next.splice(active + step, 0, ...next.splice(active, 1))
    change({ sheets: next })
    setActive(active + step)
  }
  if (failed) return <Alert type="error" message="无法读取品类配置，请刷新重试" />
  if (!options) return <Spin />
  const opts = options
  const fields = Object.entries(opts.fields).map(([value,label]) => ({ value, label }))
  const metrics = Object.entries(opts.metrics).map(([value,label]) => ({ value, label }))
  const invalid = validate(design, opts.fields)

  async function save() {
    if (!dialog?.name.trim() || saving || invalid) return
    setSaving(true)
    try {
      const { data } = await api.post<Template>(url + '/templates', {
        name: dialog.name.trim(), design, ...(!dialog.copy && template ? { id: template.id, version: template.version } : {}),
      })
      if (!mounted.current) return
      setOptions({ ...opts, templates: [...opts.templates.filter(t => t.id !== data.id), data] })
      setDesign(data.design)
      setTemplate(data)
      setDialog(undefined)
      message.success('模板已保存，下次选择月份即可复用')
    } catch { /* API displays the error. Keep the unsaved design. */ }
    finally { setSaving(false) }
  }
  async function remove() {
    if (!template) return
    setSaving(true)
    try {
      await api.delete(url + '/templates/' + template.id, { params: { version: template.version } })
      if (!mounted.current) return
      setOptions({ ...opts, templates: opts.templates.filter(t => t.id !== template.id) })
      setTemplate(undefined)
      message.success('已删除模板，当前配置仍可另存')
    } catch { /* Keep the template on conflict. */ }
    finally { setSaving(false) }
  }
  async function generate() {
    if (!month || invalid || busy) return
    invalidate()
    const token = sequence.current
    setBusy(true)
    try {
      const { data: { id } } = await api.post(url + '/runs', { month, design })
      const deadline = Date.now() + 300000
      while (sequence.current === token && Date.now() < deadline) {
        const { data } = await api.get(url + '/runs/' + id)
        if (token !== sequence.current) return
        if (data.status === 'failed') { setError(data.error); return }
        if (data.status === 'done') { setSnapshot({ id, sheets: data.result.sheets, warnings: data.result.warnings, market: data.result.market }); return }
        await new Promise(resolve => setTimeout(resolve, 900))
      }
      if (token === sequence.current) setError('等待超时，请缩小范围后重新生成')
    } catch { if (token === sequence.current) setError('生成中断，请重试') }
    finally { if (token === sequence.current) setBusy(false) }
  }
  async function download() {
    if (!snapshot) return
    const token = sequence.current
    try {
      const { data } = await api.get(url + '/runs/' + snapshot.id + '/download', { responseType: 'blob' })
      if (sequence.current !== token) return
      const a = document.createElement('a')
      a.href = URL.createObjectURL(data)
      a.download = category.name + '_' + category.code + '_' + month + '_月报.xlsx'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 2000)
    } catch { if (token === sequence.current) setError('下载失败，结果可能已过期，请重新生成') }
  }
  function place(target: 'row'|'column'|'metrics', value: string) {
    if (target === 'metrics') {
      if (opts.metrics[value] && !current.metrics.includes(value)) edit({ metrics: [...current.metrics,value] })
    } else if (opts.fields[value]) {
      if (target === 'column' && !current.column && current.row === value) {
        message.warning('行和列不能相同'); return
      }
      edit(assign(current, target, value))
    }
  }
  function zone(key: 'row'|'column'|'metrics', label: string) {
    const multi = key === 'metrics'
    const valid = drag && (multi ? opts.metrics[drag] : opts.fields[drag])
    return <div data-zone={key} className={'mr-zone' + (valid ? ' accepting' : '')}
      onDragOver={e => { if (valid) { e.preventDefault(); e.dataTransfer.dropEffect = 'copy' } }}
      onDrop={e => { e.preventDefault(); if (valid) place(key, drag); setDrag('') }}>
      <span>{label}</span>
      {multi
        ? <Select aria-label="指标" mode="multiple" options={metrics} value={current.metrics}
            optionFilterProp="label" placeholder="拖入指标" onChange={v => edit({ metrics: v })} />
        : <Select aria-label={label} showSearch optionFilterProp="label" options={fields}
            allowClear={key === 'column'} value={current[key] || undefined} placeholder="不分列"
            onChange={v => v ? place(key, v) : edit({ column: '' })} />}
    </div>
  }
  function palette(list: typeof fields, metric = false) {
    return <div className="mr-tags">{list.filter(f => f.label.includes(search.trim())).map(f =>
      <button type="button" draggable key={f.value} data-field={f.value}
        onDragStart={e => { e.dataTransfer.setData('text/plain', f.value); e.dataTransfer.effectAllowed = 'copy'; setDrag(f.value) }}
        onDragEnd={() => setDrag('')} onClick={() => place(metric ? 'metrics' : 'row', f.value)}>
        <HolderOutlined />{f.label}</button>)}</div>
  }
  return <>
    <section className="mr-panel mr-controls">
      <div className="mr-line">
        <b>我的模板</b>
        <Select aria-label="我的模板" style={{ width: 218 }} value={template?.id ?? 0}
          onChange={id => load(opts.templates.find(t => t.id === id))}
          options={[{ value: 0, label: '新建模板' }, ...opts.templates.map(t => ({ value: t.id, label: t.name }))]} />
        <Button icon={<SaveOutlined />} disabled={!!invalid || saving}
          onClick={() => setDialog({ name: template?.name ?? category.name + '月报', copy: false })}>保存模板</Button>
        {template && <>
          <Button disabled={!!invalid || saving} onClick={() => setDialog({ name: '', copy: true })}>另存为</Button>
          <Popconfirm okText="确认删除" cancelText="取消" title="删除这个个人模板？已生成的月报不受影响。" onConfirm={remove}>
            <Button disabled={saving} danger type="text">删除模板</Button>
          </Popconfirm>
        </>}
        {dirty && <small>有未保存的修改</small>}
      </div>
      <div className="mr-filters">
        <div>报告月份<Select aria-label="报告月份" value={month} placeholder="暂无已发布月份"
          options={opts.months.map(value => ({ value, label: monthName(value) }))}
          onChange={v => { invalidate(); setMonth(v) }} /></div>
        <div>国家/地区<Select aria-label="国家/地区" allowClear value={design.market ?? undefined}
          options={(opts.markets ?? []).map(value => ({ value, label: value || '未标注' }))}
          placeholder="单一市场自动识别" onChange={market => change({ market: market ?? null })} /></div>
        <div>量额口径<Select aria-label="量额口径" value={design.basis}
          options={[{value:'corrected',label:'修正优先'},{value:'original',label:'原始'}]}
          onChange={basis => change({ basis })} /></div>
        <div>缺值处理<Select aria-label="缺值处理" value={design.missing ?? 'blank'}
          options={[{value:'blank',label:'受影响指标留空'},{value:'legacy_zero',label:'旧口径 · 按零对账'}]}
          onChange={missing => change({missing})} /></div>
        {(['platforms','brands'] as const).map((key,i) => <div key={key}>{i ? '品牌' : '平台'}
          <Select aria-label={i ? '品牌' : '平台'} allowClear mode="multiple" maxTagCount="responsive"
            maxCount={i ? 100 : 50} options={choices(opts[key])} value={design[key]} placeholder="全部"
            onChange={v => change({ [key]: v })} /></div>)}
      </div>
      {!month && <Alert showIcon type="info" message="该品类暂无已发布的月度数据。可先设计并保存模板，发布后刷新此页。" />}
    </section>
    <section className="mr-panel">
      <div className="mr-line mr-tabs">
        {sheets.map((s,i) => <button key={i} aria-pressed={active === i} onClick={() => setActive(i)}>
          <TableOutlined /> {s.name || '未命名'}</button>)}
        <Button type="text" icon={<PlusOutlined />} disabled={sheets.length >= 12} onClick={() => add(false)}>新增工作表</Button>
      </div>
      <div className="mr-body">
        <aside>
          <b>字段库</b>
          <Input.Search aria-label="搜索字段" placeholder="搜索字段" allowClear value={search} onChange={e => setSearch(e.target.value)} />
          <h4>维度 · 拖至行或列</h4>
          {palette(fields)}
          <h4>指标 · 可多选</h4>
          {palette(metrics,true)}
        </aside>
        <main>
          <div className="mr-line">
            <Input aria-label="工作表名称" maxLength={31} style={{ width: 180 }}
              value={current.name} onChange={e => edit({ name: e.target.value })} />
            <Space.Compact>
              <Tooltip title="向左移动"><Button aria-label="向左移动" icon={<ArrowLeftOutlined />} disabled={!active} onClick={() => move(-1)} /></Tooltip>
              <Tooltip title="向右移动"><Button aria-label="向右移动" icon={<ArrowRightOutlined />} disabled={active === sheets.length-1} onClick={() => move(1)} /></Tooltip>
              <Tooltip title="复制工作表"><Button aria-label="复制工作表" icon={<CopyOutlined />} disabled={sheets.length >= 12} onClick={() => add(true)} /></Tooltip>
              <Popconfirm okText="确认删除" cancelText="取消" title="删除当前工作表？" disabled={sheets.length === 1}
                onConfirm={() => { change({ sheets: sheets.filter((_,i) => i !== active) }); setActive(Math.max(0,active-1)) }}>
                <Button aria-label="删除工作表" icon={<DeleteOutlined />} disabled={sheets.length === 1} />
              </Popconfirm>
            </Space.Compact>
          </div>
          <div className="mr-axes">
            {zone('row','行')}
            <Button aria-label="交换行列" icon={<SwapOutlined />} disabled={!current.column}
              onClick={() => edit({ row: current.column, column: current.row })} />
            {zone('column','列')}
          </div>
          {zone('metrics','指标')}
          {invalid && <Alert type="warning" message={invalid} />}
          <div className="mr-line mr-actions">
            <Button type="primary" loading={busy} disabled={!month || !!invalid} onClick={generate}>
              生成月报（{sheets.length} 张表）</Button>
            <Button icon={<DownloadOutlined />} disabled={!snapshot} onClick={download}>下载 Excel</Button>
          </div>
          {error && <Alert type="error" showIcon message={error} />}
          {snapshot && <div>报告市场 · {snapshot.market || '未标注'}</div>}
          {!!snapshot?.warnings?.length && <Alert type="warning" showIcon message={design.missing === 'legacy_zero' ? '旧口径，缺值按零，仅供对账' : '缺值不计为零，受影响指标留空'} description={snapshot.warnings.join('。')} />}
          {busy ? <div className="mr-wait"><Spin /> 正在汇总已发布的月度数据…</div>
            : snapshot ? <PreviewTable key={snapshot.id + '-' + active} sheet={snapshot.sheets[active]} />
            : !error && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="生成后在此预览，切换工作表查看各表结果" />}
          <div className="mr-note">占比按筛选后的列合计计算。同比对比去年同月，环比对比上月。缺少数据或分母为零时显示“—”。</div>
        </main>
      </div>
    </section>
    <Modal title="保存个人模板" open={!!dialog} onCancel={() => !saving && setDialog(undefined)}
      onOk={save} okText="确认保存" cancelText="取消" confirmLoading={saving} okButtonProps={{ disabled: !dialog?.name.trim() }}>
      <Input aria-label="模板名称" maxLength={80} value={dialog?.name} placeholder="模板名称"
        onChange={e => dialog && setDialog({ ...dialog, name: e.target.value })} />
      <p>保存当前品类的工作表、筛选和量额口径。报告月份可在下次使用时重新选择。</p>
    </Modal>
  </>
}

export default function MonthlyReports() {
  const [categories, setCategories] = useState<Category[]>()
  const [category, setCategory] = useState<Category>()
  const [dirty, setDirty] = useState(false)
  const [failed, setFailed] = useState(false)
  useEffect(() => {
    let live = true
    api.get<Category[]>(base + '/categories').then(({ data }) => {
      if (live) { setCategories(data); setCategory(data[0]) }
    }).catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [])
  useEffect(() => {
    if (!dirty) return
    function warn(e: BeforeUnloadEvent) { e.preventDefault(); e.returnValue = '' }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])
  if (failed) return <Alert type="error" message="无法获取品类，请刷新重试" />
  if (!categories) return <Spin />
  if (!category) return <Empty description="没有可用的品类，请联系管理员" />
  return <div className="mr">
    <div className="mr-line">
      <b>报告品类</b>
      <Select showSearch aria-label="报告品类" style={{ width: 265 }} optionFilterProp="label" value={category.code}
        options={categories.map(c => ({ value: c.code, label: c.name + ' · ' + c.code }))}
        onChange={code => {
          if (!dirty || window.confirm('切换品类将放弃未保存的模板修改，继续吗？')) {
            setDirty(false); setCategory(categories.find(c => c.code === code))
          }
        }} />
      <span className="mr-note">仅统计已发布的月度数据，不含周报和历史库</span>
    </div>
    <Designer key={category.code} category={category} setDirty={setDirty} />
  </div>
}
