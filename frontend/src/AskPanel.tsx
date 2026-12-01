// 问答面板（P2）：SSE 流式 + 带证据引用——无证据不回答
import { Alert, Button, Input, List, Space, Tag, Typography } from 'antd'
import { CaretRightOutlined } from '@ant-design/icons'
import { useEffect, useRef, useState } from 'react'
import { api, type Evidence } from './api'

export default function AskPanel({ paperId, onJumpEvidence, onVerifiedAnswer }: {
  paperId: number
  onJumpEvidence: (chunkId: number, page: number) => void
  onVerifiedAnswer?: (result: { answer: string; evidence: Evidence[] } | null) => void
}) {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState<string>('')
  const [evidence, setEvidence] = useState<Evidence[]>([])
  const [busy, setBusy] = useState(false)
  const [streaming, setStreaming] = useState(false)
  const [err, setErr] = useState<string | null>(null)
  const [candidates, setCandidates] = useState<Evidence[]>([])
  const controller = useRef<AbortController | null>(null)
  useEffect(() => () => controller.current?.abort(), [])

  const ask = async () => {
    if (!question.trim() || busy) return
    setBusy(true); setErr(null); setAnswer(''); setEvidence([]); setStreaming(true)
    setCandidates([]); onVerifiedAnswer?.(null)
    controller.current = new AbortController()
    try {
      await api.askPaperStream(paperId, question.trim(), {
        onEvidence: (ev) => {
          setEvidence(ev.evidence ?? [])
          if (ev.answer_override) setAnswer(ev.answer_override)
          if (ev.candidate_evidence) setCandidates(ev.candidate_evidence)
          if (ev.citation_status === 'valid' && ev.answer_override) {
            onVerifiedAnswer?.({ answer: ev.answer_override, evidence: ev.evidence ?? [] })
          }
        },
        onToken: (t) => setAnswer((prev) => prev + t),
        onError: (m) => { setErr(m); setAnswer(''); setEvidence([]); onVerifiedAnswer?.(null) },
      }, controller.current.signal)
    } catch (e) {
      if (!controller.current?.signal.aborted) setErr(String(e))
      setAnswer(''); setEvidence([]); onVerifiedAnswer?.(null)
    } finally { setBusy(false); setStreaming(false) }
  }

  const notFound = answer === '未找到'

  return (
    <div>
      <Space.Compact style={{ width: '100%' }}>
        <Input placeholder="问这篇论文（如：这篇方法的核心思路是什么？）"
          value={question} onChange={(e) => setQuestion(e.target.value)} onPressEnter={ask} />
        <Button type="primary" icon={<CaretRightOutlined />} onClick={ask} loading={busy}>提问</Button>
      </Space.Compact>
      {err && <Alert style={{ marginTop: 8 }} type="error" message={err} />}
      {answer && (
        <Alert style={{ marginTop: 10 }} type={notFound ? 'warning' : 'info'}
          message={notFound
            ? '未找到——论文中没有足够依据回答该问题（无证据不回答）'
            : <Typography.Paragraph style={{ marginBottom: 0, whiteSpace: 'pre-wrap' }}>
                {answer}{streaming && <Typography.Text type="secondary"> ▌</Typography.Text>}
              </Typography.Paragraph>} />
      )}
      {evidence.length > 0 && (
        <List size="small" style={{ marginTop: 8 }} header={<Typography.Text type="secondary">证据（点击跳原文）</Typography.Text>}
          dataSource={evidence} renderItem={(ev) => (
            <List.Item style={{ cursor: 'pointer', padding: '6px 0' }}
              onClick={() => onJumpEvidence(ev.chunk_id, ev.page_start)}>
              <div>
                <Tag color="blue">[{ev.index}] 页 {ev.page_start}{ev.page_end !== ev.page_start ? `-${ev.page_end}` : ''}</Tag>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>{ev.breadcrumb}</Typography.Text>
                <div style={{ fontSize: 12, marginTop: 2 }}>
                  {ev.quote.slice(0, 120)}…
                </div>
              </div>
            </List.Item>
          )} />
      )}
      {streaming && <Typography.Paragraph type="secondary">正在生成，引用尚未校验。</Typography.Paragraph>}
      {!streaming && candidates.length > 0 && evidence.length === 0 && <Typography.Paragraph type="secondary">
        检索到 {candidates.length} 个候选片段，未作为有效答案引用。
      </Typography.Paragraph>}
      {evidence.length > 0 && <Typography.Paragraph type="secondary">
        已核对引用编号；内容是否支持结论仍需对照原文。
      </Typography.Paragraph>}
    </div>
  )
}

