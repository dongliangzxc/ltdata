import { useEffect, useRef, useState } from 'react'
import { Alert, AutoComplete, Button, Col, Divider, Input, List, Modal, Popconfirm, Row, Select, Space, Spin, Switch, Tag, Typography, message } from 'antd'
import api, { type MatchMetadataSpec, type MatchReviewDetail } from '../../../services/api'

type Field = MatchMetadataSpec
type Pair = { field: string; value: string }
type Rule = {
  id: number; name: string; condition_field: string; condition_value: string
  requirements: Record<string, string>; enabled: boolean; version: number
}
type Config = { category: string; fields: Field[]; rules: Rule[] }
type Preview = { model_id: number; month: number; version: string; fields: Field[]; shared: Record<string, string>; specs: Record<string, string> }

function togglePayload(r: Rule, enabled: boolean) {
  const { name, condition_field, condition_value, requirements, version } = r
  return { name, condition_field, condition_value, requirements, version, enabled }
}

const emptyPair = () => ({ field: '', value: '' })

function ValueInput({ field, value, onChange, label }: {
  field?: Field; value: string; onChange: (text: string) => void; label: string
}) {
  const options = field?.spec_values?.split(/[,，;；\n]/).map(s => s.trim()).filter(Boolean).map(value => ({ value }))
  return <AutoComplete style={{ width: '100%' }} value={value} onChange={onChange} options={options}
    filterOption={(input, option) => !!option?.value.includes(input)}>
    <Input aria-label={label} placeholder={label} maxLength={500} />
  </AutoComplete>
}

function PairEditor({ fields, pair, change, remove }: {
  fields: Field[]; pair: Pair; change: (pair: Pair) => void; remove?: () => void
}) {
  return <Row gutter={8} align="middle" style={{ marginBottom: 8 }}>
    <Col span={10}><Select showSearch style={{ width: '100%' }} placeholder="选择属性"
      options={fields.map(f => ({ label: f.spec_name, value: f.spec_name }))}
      value={pair.field || undefined} onChange={field => change({ field, value: '' })} /></Col>
    <Col span={2} style={{ textAlign: 'center' }}>等于</Col>
    <Col span={10}><ValueInput field={fields.find(f => f.spec_name === pair.field)} value={pair.value}
      label="填写属性值" onChange={value => change({ ...pair, value })} /></Col>
    <Col span={2}>{remove && <Button type="link" danger onClick={remove}>移除</Button>}</Col>
  </Row>
}

export function AttributeChecks({ job, onChanged }: { job: number; onChanged: () => void }) {
  const [open, setOpen] = useState(false)
  const [config, setConfig] = useState<Config>()
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState<Rule>()
  const [name, setName] = useState('')
  const [condition, setCondition] = useState<Pair>(emptyPair)
  const [items, setItems] = useState<Pair[]>([emptyPair()])
  const url = '/match/' + job + '/attribute-checks'
  const edit = (r?: Rule) => {
    setEditing(r)
    setName(r?.name ?? '')
    setCondition(r ? { field: r.condition_field, value: r.condition_value } : emptyPair())
    setItems(r ? Object.entries(r.requirements).map(([field, value]) => ({ field, value })) : [emptyPair()])
  }
  const load = async () => setConfig((await api.get<Config>(url)).data)
  const mutate = async (action: () => Promise<unknown>) => {
    if (busy) return
    setBusy(true)
    try {
      await action()
      edit()
      onChanged()
      await load()
    } catch { /* API reports errors. Keep unsaved input. */ }
    finally { setBusy(false) }
  }
  const save = () => {
    const all = [condition, ...items]
    if (!name.trim() || all.some(p => !p.field || !p.value.trim())) return message.warning('请填全规则名称、触发条件和检查项')
    if (new Set(all.map(p => p.field)).size !== all.length) return message.warning('请选择不同的触发属性和检查属性')
    const data = {
      name, condition_field: condition.field, condition_value: condition.value,
      requirements: Object.fromEntries(items.map(p => [p.field, p.value])),
      enabled: editing?.enabled ?? true, version: editing?.version,
    }
    void mutate(() => editing ? api.put(url + '/' + editing.id, data) : api.post(url, data))
  }
  return <>
    <Button size="small" onClick={() => {
      setOpen(true)
      setConfig(undefined)
      edit()
      setBusy(true)
      void load().catch(() => setOpen(false)).finally(() => setBusy(false))
    }}>属性匹配设置</Button>
    <Modal open={open} width={760} title="属性匹配设置" footer={null} onCancel={() => !busy && setOpen(false)}>
      <Spin spinning={busy}>
        {config && <>
          <Alert showIcon type="info" message={'当前品类（' + config.category + '）的所有任务共用这些规则。满足触发条件后，任一检查项不符或缺失，商品就会进入「检查」。'} />
          <List size="small" dataSource={config.rules} locale={{ emptyText: '暂无规则，可在下方添加' }}
            style={{ maxHeight: '30vh', overflow: 'auto' }}
            renderItem={r => <List.Item actions={[
              <Switch key="state" checked={r.enabled} checkedChildren="启用" unCheckedChildren="停用" disabled={busy}
                onChange={enabled => void mutate(() => api.put(url + '/' + r.id, togglePayload(r, enabled)))} />,
              <Button key="edit" size="small" onClick={() => edit(r)}>编辑</Button>,
              <Popconfirm key="delete" title="从当前品类删除该规则？" okText="删除" cancelText="取消"
                onConfirm={() => mutate(() => api.delete(url + '/' + r.id, { params: { version: r.version } }))}>
                <Button size="small" danger>删除</Button>
              </Popconfirm>,
            ]}>
            <List.Item.Meta title={r.name} description={r.condition_field + ' = ' + r.condition_value + ' → ' +
              Object.entries(r.requirements).map(([key, v]) => key + ' = ' + v).join('，')} />
          </List.Item>} />
          <Divider orientation="left">{editing ? '编辑规则' : '新增规则'}</Divider>
          {config.fields.length < 2 ? <Alert type="warning" message="请先在品类元数据中配置至少两个属性。" /> : <>
            <Input placeholder="规则名称" maxLength={100} value={name} onChange={e => setName(e.target.value)} />
            <div style={{ margin: '12px 0 6px' }}>触发条件</div>
            <PairEditor fields={config.fields} pair={condition} change={setCondition} />
            <div style={{ margin: '12px 0 6px' }}>必须同时满足</div>
            {items.map((pair, i) => <PairEditor key={i} fields={config.fields} pair={pair}
              change={next => setItems(items.map((v, j) => i === j ? next : v))}
              remove={items.length > 1 ? () => setItems(items.filter((_, j) => i !== j)) : undefined} />)}
            <Space>
              <Button type="dashed" disabled={items.length >= Math.min(100, config.fields.length - 1)}
                onClick={() => setItems([...items, emptyPair()])}>添加检查项</Button>
              <Button type="primary" onClick={save} loading={busy}>保存规则</Button>
              {editing && <Button onClick={() => edit()}>取消编辑</Button>}
            </Space>
          </>}
        </>}
      </Spin>
    </Modal>
  </>
}

export function TaskEditButton({ detail, options, loadModels, loading, disabled, onSaved }: {
  detail: MatchReviewDetail
  options: { label: string; value: number; searchText: string }[]
  loadModels: () => void; loading: boolean; disabled: boolean; onSaved: () => void
}) {
  const [open, setOpen] = useState(false)
  const [model, setModel] = useState<number>()
  const [preview, setPreview] = useState<Preview>()
  const [changes, setChanges] = useState<Record<string, string>>({})
  const [saving, setSaving] = useState(false)
  const [search, setSearch] = useState('')
  const [reading, setReading] = useState(false)
  const seq = useRef(0)
  const url = '/match/items/' + detail.id + '/task-edit'
  useEffect(() => () => { seq.current++ }, [])
  const select = async (id?: number) => {
    const current = ++seq.current
    setModel(id)
    setPreview(undefined)
    setChanges({})
    setSearch('')
    if (!id) return
    setReading(true)
    try {
      const { data } = await api.get<Preview>(url, { params: { model_id: id } })
      if (current === seq.current && data.model_id === id) setPreview(data)
    } catch { /* API reports the error. */ }
    finally { if (current === seq.current) setReading(false) }
  }
  const save = async () => {
    if (!preview || model !== preview.model_id || saving) return
    const current = seq.current
    setSaving(true)
    try {
      const { data } = await api.put(url, { model_id: model, version: preview.version, specs: changes })
      if (seq.current !== current) return
      setOpen(false)
      if (data.check_errors.length) message.warning('修改已保存，仍有属性不符，请在「检查」中核对')
      else message.success('已保存本条商品的当月修改')
      onSaved()
    } catch { /* Retain draft on validation errors. */ }
    finally { setSaving(false) }
  }
  return <>
    <Button size="small" disabled={disabled} onClick={() => {
      setOpen(true)
      loadModels()
      void select(detail.model_id ?? undefined)
    }}>修改</Button>
    <Modal open={open} title={'修改当月商品 · ' + detail.month} width={760}
      onCancel={() => { if (!saving) { seq.current++; setReading(false); setOpen(false) } }}
      okText="保存并确认" cancelText="取消" onOk={save} confirmLoading={saving} okButtonProps={{ disabled: !preview || reading }}>
      <Typography.Paragraph ellipsis={{ rows: 2 }}>{detail.item_name}</Typography.Paragraph>
      <Alert showIcon type="info" message="仅修改本任务这条商品，不改共享型号、URL 映射或历史库。下月匹配同一商品时可沿用。" />
      <Select showSearch placeholder="选择当月型号" style={{ width: '100%', margin: '16px 0' }} value={model}
        options={options} filterOption={(input, opt) => !!opt?.searchText.includes(input.toLocaleLowerCase())}
        loading={loading} disabled={saving} onChange={select} />
      <Spin spinning={reading}>
        {preview && <>
          <Input.Search allowClear placeholder="查找属性" value={search} onChange={e => setSearch(e.target.value)} />
          <div style={{ maxHeight: '45vh', overflowY: 'auto', marginTop: 12 }}>
            {preview.fields.filter(f => f.spec_name.includes(search.trim())).map(f => {
              const name = f.spec_name
              const value = changes[name] ?? preview.specs[name] ?? ''
              const shared = preview.shared[name] ?? ''
              return <Row key={name} align="middle" gutter={8} style={{ margin: '0 0 10px' }}>
                <Col span={8}>{!!f.required && <Typography.Text type="danger">* </Typography.Text>}{name}</Col>
                <Col span={11}><ValueInput field={f} label={name} value={value}
                  onChange={v => setChanges(prev => ({ ...prev, [name]: v }))} /></Col>
                <Col span={5}>{value !== shared && <Button size="small" type="link" title={shared || '空值'}
                  onClick={() => setChanges(prev => ({ ...prev, [name]: shared }))}>恢复共享值</Button>}</Col>
              </Row>
            })}
          </div>
        </>}
      </Spin>
    </Modal>
  </>
}

export function CheckErrors({ detail, refresh }: { detail: MatchReviewDetail; refresh: () => void }) {
  const errors = detail.check_errors ?? []
  if (!errors.length) return null
  const params = new URLSearchParams({ category: detail.category_code || '', model: detail.model_code || '' })
  return <Alert type="error" showIcon message={'属性检查未通过 · ' + errors.length + ' 项'}
    description={<>
      {errors.map((e, i) => <div key={i} style={{ overflowWrap: 'anywhere' }}>
        <Tag color="red">{e.rule}</Tag>{e.condition}，{e.field} 应为「{e.expected}」，实际为「{e.actual || '未填写'}」
      </div>)}
      <Space wrap>
        <a href={'/models?' + params} target="_blank" rel="noreferrer">产品属性管理（共享型号）</a>
        <Button size="small" onClick={refresh}>重新检查</Button>
      </Space>
    </>} />
}
