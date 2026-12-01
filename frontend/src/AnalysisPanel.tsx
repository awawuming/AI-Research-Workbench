import { Alert, Button, Collapse, Input, Select, Space, Tag, Typography } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type AnalysisMode, type AnalysisRequest, type AnalysisResult, type AnalysisSource, type TextSelection } from './api'

export interface OpenPaper { paper_id: number; file_id: number; title: string }
const STATUSES: Record<string, string> = { complete: '引用编号有效 · 内容需核对', running: '生成中',
  invalid: '引用校验未通过', cancelled: '已取消', failed: '分析失败', not_found: '未找到依据' }
export default function AnalysisPanel({ ownerId, papers, launch, onLocate, onSettings }: {
  ownerId: number; papers: OpenPaper[]; launch?: { mode: AnalysisMode; selection: TextSelection }
  onLocate: (source: AnalysisSource) => void; onSettings: () => void
}) {
  const [mode, setMode] = useState<AnalysisMode>(launch?.mode ?? 'question')
  const [question, setQuestion] = useState('')
  const [selection, setSelection] = useState(launch?.selection)
  const [compareIds, setCompareIds] = useState<number[]>(papers.map(p => p.paper_id).slice(0, 6))
  const [busy, setBusy] = useState(false)
  const [answer, setAnswer] = useState('')
  const [result, setResult] = useState<AnalysisResult | null>(null)
  const [sources, setSources] = useState<AnalysisSource[]>([])
  const [error, setError] = useState<string | null>(null)
  const [history, setHistory] = useState<AnalysisResult[]>([])
  const [force, setForce] = useState(false)
  const controller = useRef<AbortController | null>(null)
  const previewController = useRef<AbortController | null>(null)
  const runId = useRef<number | null>(null)
  const live = useRef(true)
  const refresh = useCallback(() => api.analysisHistory(ownerId).then(value => { if (live.current) setHistory(value) }).catch(() => {}), [ownerId])
  useEffect(() => {
    live.current = true; void refresh()
    return () => {
      live.current = false
      controller.current?.abort()
      previewController.current?.abort()
      if (runId.current) void api.cancelAnalysis(runId.current)
    }
  }, [ownerId, refresh])
  const body = (): AnalysisRequest => {
    const ids = mode === 'compare' ? [ownerId, ...compareIds.filter(id => id !== ownerId)]
      : selection ? [ownerId, selection.paper_id].filter((id, i, a) => a.indexOf(id) === i) : [ownerId]
    return { mode, paper_ids: ids, question, selection, force,
      document_files: Object.fromEntries(papers.map(p => [p.paper_id, p.file_id])) }
  }
  const preview = async () => {
    previewController.current?.abort()
    const abort = new AbortController(); previewController.current = abort
    setError(null)
    try { const result = await api.analysisPreview(body(), abort.signal); if (!abort.signal.aborted) setSources(result.sources) }
    catch (e) { if (!abort.signal.aborted) setError(String(e)) }
  }
  const start = async () => {
    if (busy) return
    previewController.current?.abort()
    const abort = new AbortController(); controller.current = abort
    setBusy(true); setAnswer(''); setResult(null); setError(null); runId.current = null
    try {
      await api.analyze(body(), {
        onStart: run => { if (live.current && controller.current === abort && !abort.signal.aborted) { runId.current = run.id; setSources(run.sources); setResult(run) } },
        onToken: token => { if (live.current && controller.current === abort && !abort.signal.aborted) setAnswer(previous => previous + token) },
        onDone: run => { if (live.current && controller.current === abort && !abort.signal.aborted) { setResult(run); setAnswer(run.answer); runId.current = null } },
      }, abort.signal)
    } catch (e) {
      if (!abort.signal.aborted && live.current && controller.current === abort) { setError(String(e)); setAnswer(''); setResult(null) }
    } finally {
      if (live.current && controller.current === abort) { setBusy(false); void refresh() }
    }
  }
  const cancel = () => {
    controller.current?.abort()
    if (runId.current) void api.cancelAnalysis(runId.current)
    runId.current = null; setBusy(false); setAnswer(''); setResult(null); setError('本次分析已取消；可重新开始。')
  }
  return <section aria-label="论文分析">
    <Space wrap><Typography.Text strong>分析与审阅</Typography.Text><Button size="small" onClick={onSettings}>分析 API 设置</Button></Space>
    <Typography.Paragraph type="secondary">仅依据提供的片段分析，结果与原文分开保存。可先预览发送内容。</Typography.Paragraph>
    {error && <Alert type="warning" title={error} />}
    <fieldset disabled={busy} style={{ border: 0, padding: 0 }}>
      <Select aria-label="分析方式" value={mode} onChange={setMode} style={{ width: '100%', marginBottom: 10 }} options={[
        { value: 'question', label: '带来源提问' }, { value: 'explain', label: '解释选中文字' },
        { value: 'review', label: '审阅方法与实验片段' }, { value: 'compare', label: '跨论文比较' }]} />
      {selection && <Alert type="info" title={`选区 · 第 ${selection.page} 页`} description={<>
        <Typography.Paragraph ellipsis={{ rows: 3, expandable: true }}>{selection.text}</Typography.Paragraph>
        <Button size="small" onClick={() => setSelection(undefined)}>清除选区</Button>
      </>} />}
      {mode === 'compare' && <Select aria-label="比较论文" mode="multiple" maxCount={6} value={compareIds} onChange={setCompareIds}
        style={{ width: '100%', margin: '10px 0' }} options={papers.map(p => ({ value: p.paper_id, label: p.title }))} />}
      <Input.TextArea aria-label="分析问题" rows={3} maxLength={4000} value={question} onChange={e => setQuestion(e.target.value)}
        placeholder="例如：这项结论由哪个实验支持？与另一篇论文的数据条件是否可比？" style={{ marginTop: 10 }} />
      <Space wrap style={{ margin: '10px 0' }}>
        <Button onClick={() => void preview()}>预览发送片段</Button>
        <Button type="primary" onClick={() => void start()} disabled={mode === 'explain' && !selection}>开始分析</Button>
        <Button onClick={() => setForce(value => !value)}>{force ? '本次重新生成' : '优先复用已完成结果'}</Button>
      </Space>
    </fieldset>
    {busy && <Space><Tag color="processing">生成中 · 引用尚未校验</Tag><Button onClick={cancel}>取消分析</Button></Space>}
    {result && !busy && <Space wrap><Tag>{result.provider} / {result.model}</Tag>
      <Tag color={result.status === 'complete' ? 'green' : 'orange'}>{STATUSES[result.status] ?? '待核对'}</Tag>
      <Button size="small" href={api.analysisExportUrl(result.id)}>导出分析记录</Button></Space>}
    {answer && <Typography.Paragraph className="analysis-answer">{answer}</Typography.Paragraph>}
    {sources.length > 0 && <Collapse size="small" items={[{ key: 'sources', label: `来源与发送片段（${sources.length}）`, children:
      sources.map(source => <article key={source.index} className="source-snippet">
        <Button type="link" size="small" onClick={() => onLocate(source)}>[{source.index}] {source.paper_title} · 第 {source.page} 页</Button>
        <Typography.Paragraph ellipsis={{ rows: 3, expandable: true }}>{source.quote}</Typography.Paragraph>
      </article>) }]} />}
    <Select aria-label="历史分析" allowClear style={{ width: '100%', marginTop: 12 }} placeholder="查看最近 50 条分析记录"
      value={undefined} options={history.map(run => ({ value: run.id, label: `#${run.id} · ${STATUSES[run.status] ?? '待核对'} · ${run.question || '论文分析'}` }))}
      onChange={id => { const run = history.find(row => row.id === id); if (run) { setResult(run); setAnswer(run.answer); setSources(run.sources) } }} disabled={busy} />
  </section>
}
