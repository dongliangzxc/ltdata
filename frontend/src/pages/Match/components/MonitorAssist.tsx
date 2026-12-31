import { useEffect, useRef, useState } from 'react'
import { Alert, Button, Drawer, Empty, Pagination, Popconfirm, Segmented, Space, Spin, Tag } from 'antd'
import { FileSearchOutlined, UndoOutlined } from '@ant-design/icons'
import api from '../../../services/api'
import './monitorAssist.css'

type Choice = {
  id: number; code: string; brand: string; evidence: string; issue: string
  specs: Record<string, string | null>
}
type Row = {
  id: number; status: string; title: string; brand: string; market: string; month: number
  version: string; previous?: string; conflict: string; hint?: string; source: string
  attributes: Record<string, string[]>; choices: Choice[]
}
type Page = { total: number; items: Row[] }
type Action = { match_id: number; version: string; action: 'accept'|'dispute'|'undo'; model_id?: number }
type Result = { id: number; status: string; version?: string }
const sources: Record<string, string> = { historical: '上月历史库', s0: '链接映射', previous_edit: '上月人工修改' }
const units: Record<string, string> = { '刷新率': ' Hz', '尺寸': ' 英寸' }
const stateNames: Record<string, string> = { confirmed: '已人工确认', model_pending: '待核对型号及属性', disputed: '已转争议复核' }

export default function MonitorAssist({ job, onChange }: { job: number; onChange: (job: number) => Promise<void> }) {
  const [open, setOpen] = useState(false)
  const [scope, setScope] = useState('pending')
  const [page, setPage] = useState(1)
  const [seq, setSeq] = useState(0)
  const [busy, setBusy] = useState(false)
  const [data, setData] = useState<Page>()
  const [done, setDone] = useState<Result>()
  const [error, setError] = useState('')
  const saving = useRef(false)
  const url = '/match/ai/monitor/' + job
  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    setData(undefined)
    setError('')
    api.get<Page>(url, { params: { scope, page }, signal: controller.signal }).then(({data: next}) => {
      if (controller.signal.aborted) return
      if (page > 1 && !next.items.length) setPage(page - 1)
      else setData(next)
    }).catch(() => { if (!controller.signal.aborted) setError('读取建议失败，请刷新或检查任务权限。') })
    return () => controller.abort()
  }, [open, page, scope, seq, url])

  async function act(body: Action) {
    if (saving.current) return
    saving.current = true
    setBusy(true)
    try {
      const res = await api.post<Result>(url + '/review', body)
      setDone(res.data)
      setSeq(n => n + 1)
      await onChange(job)
    } catch (e: any) {
      setError(e.response?.data?.detail || '操作失败，请核对任务状态。')
    } finally {
      saving.current = false
      setBusy(false)
    }
  }

  return <>
    <Button icon={<FileSearchOutlined />} type="primary" onClick={() => setOpen(true)}>显示器辅助复核</Button>
    <Drawer title="显示器辅助复核" width="min(960px, 100vw)" open={open} onClose={() => !busy && setOpen(false)}
      extra={<Button disabled={busy} onClick={() => setSeq(n => n+1)}>重新核验</Button>}>
      <div className="monitor-aid">
        <Space wrap>
          <Segmented disabled={busy} value={scope} options={[{label:'辅助标注',value:'pending'}, {label:'历史核验',value:'history'}]}
            onChange={value => {setScope(String(value)); setPage(1); setData(undefined); if (!done?.version) setDone(undefined)}} />
          {data && <span>{data.total} 条 · 当前任务 #{job}</span>}
        </Space>
        <p>{scope === 'pending' ? '从同品类在用型号中查找，展示最多 3 个建议。证据不足时，请返回商品复核人工检索。'
          : '争议优先，同组按销额降序。蓝色提示保留原结果，有疑问可转争议。请人工核实历史库与链接映射的来源市场。'} 仅改本任务，不改历史库或全局链接，已发布数据需重新发布。</p>
        {done && <Alert type="success" showIcon message={done.version ? stateNames[done.status] : '已撤销本次操作'}
          action={done.version && <Button icon={<UndoOutlined />} size="small" disabled={busy}
            onClick={() => act({ match_id:done.id, version:done.version!, action:'undo' })}>撤销</Button>} />}
        {error && <Alert type="error" message={error} showIcon/>}
        {!data && !error && <Spin tip="正在本机检索型号"><div style={{height:160}}/></Spin>}
        {data && !data.total && <Empty description="当前没有需要核验的商品"/>}
        {data?.items.map(r => <article key={r.id}>
          <div className="ma-head"><span>#{r.id}　{r.market || '市场未标注'}　{r.month}　{r.brand}</span>
            <Tag>{r.choices.length ? '型号与规格核对' : '仅规则核对'}</Tag>
          </div>
          <h3>{r.title || '缺少标题'}</h3>
          <Space wrap>{Object.entries(r.attributes).map(([k,vs]) =>
            <Tag key={k}>{k}　{vs.join(' / ')}{units[k]}</Tag>)}</Space>
          {r.previous && <div className="ma-prev">{sources[r.source]}　<b>{r.previous}</b>
            {r.status === 'disputed' ? <Tag color="orange">争议复核</Tag> :
            <Button size="small" disabled={busy || !!error} onClick={() => act({match_id:r.id,version:r.version,action:'dispute'})}>转争议复核</Button>}</div>}
          {r.conflict && <div className="ma-warn">
            {r.previous && <b>{r.status === 'disputed' ? '已转争议' : '发现冲突 · 原状态未变'}　</b>}{r.conflict}
          </div>}
          {r.hint && !r.conflict && <div className="ma-hint"><b>规格提示 · 保留原匹配</b>　{r.hint}</div>}
          {!r.conflict && !r.hint && r.previous && <p>未发现明确冲突，仍需核对标题是否完整。</p>}
          {r.choices.length > 1 && r.choices[0].issue && r.choices.every(c => c.issue === r.choices[0].issue) &&
            <div className="ma-warn">{r.choices[0].issue}</div>}
          {r.choices.map((m,i) => <div key={m.id} className="ma-choice">
            <div><b>{i+1}. {m.brand}　{m.code}</b><p>{Object.entries(m.specs).filter(([,v]) => v).map(([k,v])=> k+' '+v).join(' · ')}</p>
              {m.evidence && <div>标题命中　<mark>{m.evidence}</mark></div>}
              {m.issue && (r.choices.length === 1 || r.choices.some(c => c.issue !== m.issue)) && <div className="ma-warn">{m.issue}</div>}</div>
            {(!r.previous || r.status === 'disputed') && !m.issue &&
              <Popconfirm title={'确认选择 '+m.code+'？'} description="仅用于本条商品，必填属性不完整时进入待核对。"
                onConfirm={() => act({match_id:r.id,version:r.version,action:'accept',model_id:m.id})} okText="确认采纳" cancelText="取消">
                <Button type="primary" disabled={busy || !!error}>采纳型号</Button>
              </Popconfirm>}
          </div>)}
        </article>)}
        {data && data.total > 10 && <Pagination current={page} total={data.total} showSizeChanger={false} disabled={busy} onChange={p=>setPage(p)}/>}
      </div>
    </Drawer>
  </>
}
