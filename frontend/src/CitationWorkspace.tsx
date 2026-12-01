import { Alert, Button, Empty, Select, Space, Spin, Typography, Upload } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type CitationMarker, type CitationMatch, type CitationResolution, type RelatedPassages, type SelectionAction, type TextSelection } from './api'
import DocumentPane, { type DocumentPaneHandle } from './DocumentPane'

const BASIS = { doi: 'DOI 一致', arxiv: 'arXiv ID 一致', title: '标题候选 · 需确认' }

export default function CitationWorkspace({ paperId, fileId, marker, number, onNumber, onReturn, onOpenDocument, onLocateDocument, onSelection, onCollect }: {
  paperId: number; fileId: number; marker: CitationMarker; number: number
  onNumber: (number: number) => void; onReturn: () => void
  onOpenDocument?: (paper: CitationMatch) => void
  onLocateDocument?: (paper: CitationMatch, anchor: { page: number; rects: import('./api').PdfRect[] }) => void
  onSelection?: (selection: TextSelection, action: SelectionAction) => void
  onCollect?: (chunkId: number) => void
}) {
  const [resolution, setResolution] = useState<CitationResolution | null>(null)
  const [selected, setSelected] = useState<CitationMatch | null>(null)
  const [related, setRelated] = useState<RelatedPassages | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [locating, setLocating] = useState(false)
  const [attempt, setAttempt] = useState(0)
  const [uploading, setUploading] = useState(false)
  const [expanded, setExpanded] = useState(false)
  const pane = useRef<DocumentPaneHandle>(null)
  const request = useRef<AbortController | null>(null)
  const locateRequest = useRef(0)
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    // This is a request-controller ref, not a DOM ref: dispose the latest in-flight request.
    // eslint-disable-next-line react-hooks/exhaustive-deps
    return () => { mounted.current = false; request.current?.abort(); locateRequest.current++ }
  }, [])

  const findRelated = useCallback(async (match: CitationMatch) => {
    request.current?.abort()
    const abort = new AbortController(); request.current = abort
    setBusy(true); setRelated(null); setError(null)
    try {
      const result = await api.relatedCitation(paperId, { file_id: fileId, marker_id: marker.id,
        number, target_paper_id: match.paper_id, target_file_id: match.paper_file_id! }, abort.signal)
      if (!abort.signal.aborted) setRelated(result)
    } catch (e) { if (!abort.signal.aborted) setError(String(e)) }
    finally { if (!abort.signal.aborted) setBusy(false) }
  }, [paperId, fileId, marker.id, number])
  const choose = useCallback((match: CitationMatch) => {
    locateRequest.current++; setLocating(false); setSelected(match); setRelated(null); setError(null)
    if (match.paper_file_id) void findRelated(match)
    if (match.paper_file_id) onOpenDocument?.(match)
  }, [findRelated, onOpenDocument])
  useEffect(() => {
    const abort = new AbortController()
    api.resolveCitation(paperId, { file_id: fileId, marker_id: marker.id, number }, abort.signal)
      .then(result => {
        if (abort.signal.aborted) return
        setResolution(result)
        if (result.status === 'matched' && result.matches.length === 1) choose(result.matches[0])
      }).catch(e => { if (!abort.signal.aborted) setError(String(e)) })
    return () => abort.abort()
  }, [paperId, fileId, marker.id, number, attempt, choose])

  const locate = async (chunkId: number) => {
    if (!selected) return
    const generation = ++locateRequest.current
    setLocating(true)
    try {
      const loc = await api.locateChunk(selected.paper_id, chunkId)
      if (!mounted.current || generation !== locateRequest.current) return
      if (loc.paper_file_id !== selected.paper_file_id) {
        setError('目标 PDF 版本已变化，请重新匹配文献后定位。'); return
      }
      const first = loc.locations[0]
      const anchor = { page: first?.page ?? loc.page_start, rects: first?.rects ?? [] }
      if (onLocateDocument) onLocateDocument(selected, anchor)
      else pane.current?.locate(anchor)
      setExpanded(false)
      if (!first) setError('已跳到候选页，未找到精确文本位置；请对照本页原文。')
    } catch (e) { if (mounted.current && generation === locateRequest.current) setError(String(e)) }
    finally { if (mounted.current && generation === locateRequest.current) setLocating(false) }
  }
  const entry = resolution?.reference
  const externalUrl = entry?.doi ? `https://doi.org/${encodeURI(entry.doi)}`
    : entry?.arxiv_id ? `https://arxiv.org/abs/${entry.arxiv_id}` : null
  const upload = async (file: File) => {
    if (!selected || uploading) return
    setUploading(true)
    try {
      const result = await api.importFiles([file], 'new_version', selected.paper_id)
      if (!mounted.current) return
      if (result.imported) { setAttempt(v => v + 1); setError('PDF 已导入，解析和索引完成后可重新检索。') }
      else setError(result.items[0]?.message ?? '没有导入新文件，请检查是否已在库内。')
    } catch (e) { if (mounted.current) setError(String(e)) }
    finally { if (mounted.current) setUploading(false) }
  }

  if (onOpenDocument && selected?.paper_file_id && resolution && !expanded) return <section className="citation-compact" aria-label="参考文献工作区">
    <Space wrap>
      <Typography.Text strong>引用 {marker.label}</Typography.Text>
      <Button size="small" onClick={onReturn}>返回原引用位置</Button>
      <Button size="small" onClick={() => setExpanded(true)}>文献与候选（{related?.candidates.length ?? 0}）</Button>
      <Button size="small" disabled={!related?.candidates.length || locating} onClick={() => {
        if (related?.candidates[0]) void locate(related.candidates[0].chunk_id)
      }}>定位首条候选</Button>
      {busy && <Button size="small" onClick={() => { request.current?.abort(); setBusy(false) }}>取消检索</Button>}
    </Space>
    {busy && <Typography.Paragraph type="secondary">正在检索候选段落，下方原文可继续阅读。</Typography.Paragraph>}
    {!busy && related && related.status !== 'candidates' && <Typography.Paragraph type="secondary">{related.message}</Typography.Paragraph>}
    {error && <Alert type="warning" title={error} />}
  </section>
  return <section className="citation-workspace" aria-label="参考文献工作区">
    {onOpenDocument && selected?.paper_file_id && <Button size="small" onClick={() => setExpanded(false)}>收起引用详情</Button>}
    <Space wrap>
      <Typography.Title level={5} style={{ margin: 0 }}>参考文献 {marker.style === 'author-year' ? marker.label : `[${number}]`}</Typography.Title>
      {marker.numbers.length > 1 && <Select aria-label="引用组中的文献" value={number} onChange={onNumber}
        options={marker.numbers.map(value => ({ value, label: marker.reference_labels?.[value] ?? `[${value}]` }))} />}
      <Button onClick={onReturn}>返回原引用位置</Button>
      <Button size="small" onClick={() => { request.current?.abort(); setBusy(false); setAttempt(v => v + 1) }}>重新匹配</Button>
    </Space>
    <details className="citation-context"><summary>查看主论文的引用上下文</summary><p>{marker.context}</p></details>
    {error && <Alert type="warning" title={error} />}
    {!resolution && !error && <Spin tip="正在匹配参考文献" />}
    {resolution && <>
      <Typography.Paragraph type="secondary">{resolution.message}</Typography.Paragraph>
      <details className="reference-metadata" open={!selected}>
      <summary>文献条目与匹配依据</summary>
      {entry && <Typography.Paragraph className="reference-entry" ellipsis={{ rows: 3, expandable: true }}>{entry.text}</Typography.Paragraph>}
      {resolution.matches.length > 0 && <div className="reference-matches">
        {resolution.matches.map(match => <Button key={match.paper_id} block
          type={selected?.paper_id === match.paper_id ? 'primary' : 'default'}
          onClick={() => choose(match)} title={match.title}>
          {BASIS[match.basis]} · {match.title}
        </Button>)}
      </div>}
      </details>
      {resolution.status === 'missing' && <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="库内缺少匹配文献，导入后点击重新匹配。" />}
      {(externalUrl || selected?.url) && <a href={selected?.url ?? externalUrl!} target="_blank" rel="noreferrer">打开论文来源链接</a>}
    </>}
    {selected && !selected.paper_file_id && <>
      <Alert type="info" title="已匹配文献条目，但还没有 PDF。可在这里为该条目导入文件。" />
      <Upload accept=".pdf" showUploadList={false} maxCount={1} disabled={uploading}
        beforeUpload={file => { void upload(file); return false }}>
        <Button loading={uploading}>导入参考论文 PDF</Button>
      </Upload>
    </>}
    {selected?.paper_file_id && <>
      <div className="related-passages">
        <Space wrap>
          <Typography.Text strong>相关段落候选</Typography.Text>
          <Button size="small" disabled={busy} onClick={() => void findRelated(selected)}>重新检索</Button>
          {busy && <Button size="small" onClick={() => { request.current?.abort(); setBusy(false) }}>取消检索</Button>}
        </Space>
        {busy && <Typography.Paragraph type="secondary">正在使用本地索引检索；下方 PDF 可以继续阅读。</Typography.Paragraph>}
        {related && <Typography.Paragraph type="secondary">{related.message}</Typography.Paragraph>}
        {related?.status === 'not_parsed' && <Button size="small" onClick={async () => {
          try { await api.parsePaper(selected.paper_id); setError('已派发解析任务，任务完成后请重新检索。') }
          catch (e) { setError(String(e)) }
        }}>解析目标论文</Button>}
        {related?.candidates.map(hit => <article key={hit.chunk_id} className="passage-candidate">
          <Button size="small" type="link" disabled={locating} onClick={() => void locate(hit.chunk_id)}>
            定位候选 · 第 {hit.page_start}{hit.page_end !== hit.page_start ? `–${hit.page_end}` : ''} 页
          </Button>
          {onCollect && <Button size="small" onClick={() => onCollect(hit.chunk_id)}>收藏到证据夹</Button>}
          <Typography.Paragraph ellipsis={{ rows: 3, expandable: true }}>{hit.text}</Typography.Paragraph>
        </article>)}
      </div>
      {!onOpenDocument && <DocumentPane key={`${selected.paper_id}:${selected.paper_file_id}`} ref={pane}
        paperId={selected.paper_id} fileId={selected.paper_file_id} title={selected.title} onSelection={onSelection} />}
    </>}
  </section>
}
