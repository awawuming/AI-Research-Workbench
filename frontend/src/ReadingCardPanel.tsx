import { Alert, App, Button, Collapse, Input, Select, Space, Tag, Typography } from 'antd'
import { useEffect, useState } from 'react'
import { api, CARD_FIELDS, type CardField, type Evidence, type ReadingCard } from './api'
import AskPanel from './AskPanel'

export default function ReadingCardPanel({ paperId, onJumpEvidence, onDirtyChange }: {
  paperId: number
  onJumpEvidence: (chunkId: number, page: number) => void
  onDirtyChange: (dirty: boolean) => void
}) {
  const { message } = App.useApp()
  const [card, setCard] = useState<ReadingCard | null>(null)
  const [field, setField] = useState<CardField>('problem')
  const [dirty, setDirty] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [verified, setVerified] = useState<{ answer: string; evidence: Evidence[] } | null>(null)

  useEffect(() => {
    let active = true
    api.getReadingCard(paperId).then(c => { if (active) setCard(c) })
      .catch(e => { if (active) setError(String(e)) })
    return () => { active = false }
  }, [paperId])
  useEffect(() => { onDirtyChange(dirty) }, [dirty, onDirtyChange])
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [dirty])

  const edit = (patch: Partial<ReadingCard>) => {
    setCard(c => c ? { ...c, ...patch } : c); setDirty(true)
  }
  const save = async () => {
    if (!card || busy) return
    setBusy(true); setError(null)
    try {
      setCard(await api.saveReadingCard(paperId, card)); setDirty(false)
      message.success('阅读卡片已保存')
    } catch (e) { setError(String(e)) } finally { setBusy(false) }
  }

  return <div>
    <Typography.Title level={5}>问答与阅读卡片</Typography.Title>
    <Collapse size="small" items={[{ key: 'local', label: '本地问答（可选）', children:
      <AskPanel key={paperId} paperId={paperId} onJumpEvidence={onJumpEvidence} onVerifiedAnswer={setVerified} /> }]} />
    {error && <Alert type="error" title={error} style={{ marginTop: 12 }} />}
    {!card ? <Typography.Paragraph>正在加载阅读卡片…</Typography.Paragraph> : <>
      <Space wrap style={{ margin: '16px 0' }}>
        <Button type="primary" onClick={save} loading={busy} disabled={!dirty}>保存卡片</Button>
        <Button href={api.readingCardExportUrl(paperId)} disabled={dirty}>导出 Markdown</Button>
        <Tag color={dirty ? 'orange' : 'green'}>{dirty ? '有未保存修改' : `已保存 · 版本 ${card.revision}`}</Tag>
      </Space>
      <Typography.Paragraph type="secondary">AI 草稿不会自动覆盖我的笔记。导出使用已保存内容。</Typography.Paragraph>
      <fieldset disabled={busy} style={{ border: 0, padding: 0, minWidth: 0 }}>
        <Select value={field} onChange={setField} style={{ width: '100%', marginBottom: 12 }}
          options={Object.entries(CARD_FIELDS).map(([value, label]) => ({ value, label }))} />
        <Typography.Text strong>我的笔记 · {CARD_FIELDS[field]}</Typography.Text>
        <Input.TextArea rows={6} maxLength={20000} value={card.notes[field] ?? ''}
          onChange={e => edit({ notes: { ...card.notes, [field]: e.target.value } })}
          placeholder="用自己的话解释方法、证据和疑问" />
        <Typography.Paragraph style={{ margin: '12px 0 4px' }} strong>AI 草稿（待核对）</Typography.Paragraph>
        <Input.TextArea rows={4} value={card.ai_drafts[field] ?? ''} readOnly />
        <Space wrap style={{ margin: '8px 0' }}>
          <Button disabled={!verified} onClick={() => verified && edit({
            ai_drafts: { ...card.ai_drafts, [field]: verified.answer },
            ai_evidence: { ...card.ai_evidence, [field]: verified.evidence },
          })}>将本次有效引用回答存为本栏草稿</Button>
          <Button disabled={!verified} onClick={() => {
            if (!verified) return
            const refs = [...(card.evidence[field] ?? [])]
            for (const ref of verified.evidence) if (!refs.some(r => r.chunk_id === ref.chunk_id)) refs.push(ref)
            edit({ evidence: { ...card.evidence, [field]: refs.slice(0, 20) } })
          }}>绑定本次回答的引用</Button>
        </Space>
        {(card.ai_evidence[field] ?? []).map(ref => <Button key={ref.index} type="link" size="small"
          onClick={() => onJumpEvidence(ref.chunk_id, ref.page_start)}>
          草稿引用 [{ref.index}] · 第 {ref.page_start} 页
        </Button>)}
        {(card.evidence[field] ?? []).map(ref => <div key={ref.chunk_id} style={{ marginBottom: 8 }}>
          <Button type="link" size="small" onClick={() => onJumpEvidence(ref.chunk_id, ref.page_start)}>
            证据 · 第 {ref.page_start} 页{ref.parsed_document_id ? ` · 解析版本 ${ref.parsed_document_id}` : ' · 待保存'}
          </Button>
          <Button type="text" danger size="small" onClick={() => edit({ evidence: {
            ...card.evidence, [field]: card.evidence[field]?.filter(r => r.chunk_id !== ref.chunk_id),
          } })}>移除</Button>
          <Typography.Paragraph ellipsis={{ rows: 2, expandable: true }}>{ref.quote}</Typography.Paragraph>
        </div>)}
        <label>复习日期 <Input type="date" value={card.review_date ?? ''}
          onChange={e => edit({ review_date: e.target.value || null })} /></label>
      </fieldset>
    </>}
  </div>
}
