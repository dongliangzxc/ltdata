import { useEffect, useRef, useState } from 'react'
import { Alert, Button, List, Modal, Progress, Space, Tag, Typography } from 'antd'
import { RobotOutlined } from '@ant-design/icons'
import { confirmMatchByModel } from '../../../services/api'
import type { AiMatchConfirmation } from '../../../services/api'
import { runAiConfirmationBatch } from '../utils/aiConfirmationBatch.mjs'

const names: Record<string, string> = { ai_confirmed: '模型确认', attrs_pending: '待补属性', uncertain: '保留待处理', error: '未处理' }
type Result = AiMatchConfirmation & { title?: string }

export default function AiConfirmAction({ jobId, ids, crossPage, selectPage, onDone, visible }: {
  visible: boolean; jobId: number; ids: number[]; crossPage: boolean; selectPage: () => void; onDone: (job: number) => void
}) {
  const [open, setOpen] = useState(false)
  const [running, setRunning] = useState(false)
  const [results, setResults] = useState<Result[]>([])
  const [total, setTotal] = useState(0)
  const stop = useRef(false)
  const mounted = useRef(true)
  const runningRef = useRef(false)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false; stop.current = true } }, [])
  useEffect(() => { stop.current = true; setOpen(false); setResults([]) }, [jobId])

  async function execute() {
    if (runningRef.current || !ids.length || ids.length > 50 || crossPage) return
    const selected = [...ids], sourceJob = jobId
    runningRef.current = true; stop.current = false; setRunning(true); setTotal(selected.length); setResults([])
    try {
      await runAiConfirmationBatch(selected, {
        request: id => confirmMatchByModel(id).then(response => response.data),
        shouldContinue: () => !stop.current && mounted.current,
        onResult: result => { if (mounted.current) setResults(previous => [...previous, result]) },
      })
    } finally {
      runningRef.current = false
      if (mounted.current) { setRunning(false); onDone(sourceJob) }
    }
  }
  return <>
    {visible && <Space wrap style={{ marginBottom: 12, padding: '10px 12px', borderLeft: '3px solid #08979c', background: '#f0faf9', width: '100%' }}>
      <RobotOutlined style={{ color: '#08979c' }} />
      <Typography.Text strong>模型复核候选</Typography.Text>
      <Button size="small" onClick={selectPage} disabled={running}>勾选当前页</Button>
      <Button onClick={() => { setOpen(true); setResults([]); setTotal(ids.length) }} disabled={running || crossPage || ids.length === 0 || ids.length > 50}>
        模型确认已选（{ids.length}）
      </Button>
      <Typography.Text type="secondary">每批最多50条；只从现有候选选择，无法判断的保留待处理。{crossPage ? '请先取消跨页选择。' : ''}</Typography.Text>
    </Space>}
    <Modal open={open} title="模型确认候选型号" width={720} maskClosable={!running} closable={!running}
      onCancel={() => setOpen(false)} footer={running
        ? <Button onClick={() => { stop.current = true }}>停止后续请求</Button>
        : <Space><Button onClick={() => setOpen(false)}>关闭</Button>{!results.length && <Button type="primary" disabled={!ids.length || ids.length > 50} onClick={() => void execute()}>开始模型确认</Button>}</Space>}>
      <Alert type="info" showIcon message="确认后可发布和导出；缺必填属性的进入待补属性。"
        description="将商品标题、原品牌及候选型号资料发送给已配置的模型，消耗模型额度。已发出的请求会完成；停止或离开页面只取消后续请求。" />
      {(running || results.length > 0) && <Progress percent={total ? Math.round(results.length / total * 100) : 0} status={running ? 'active' : 'normal'} format={() => `${results.length} / ${total}`} />}
      <List dataSource={results} style={{ maxHeight: 360, overflowY: 'auto' }} locale={{ emptyText: '准备好后开始；不会改动未勾选的记录。' }}
        renderItem={result => <List.Item><Space align="start"><Tag color={result.outcome === 'ai_confirmed' ? 'cyan' : result.outcome === 'error' ? 'red' : 'orange'}>{names[result.outcome]}</Tag><div><Typography.Text strong>记录 {result.id}</Typography.Text><div>{result.reason}</div></div></Space></List.Item>} />
    </Modal>
  </>
}
