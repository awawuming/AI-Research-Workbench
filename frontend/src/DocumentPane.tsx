import { Alert, Button, Input, InputNumber, Segmented, Select, Space, Spin, Typography } from 'antd'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { forwardRef, useCallback, useEffect, useImperativeHandle, useRef, useState } from 'react'
import { api, type CitationMarker, type PdfRect, type SelectionAction, type TextSelection } from './api'
import { loadView, saveView, type ViewState } from './readingState'
import SelectionToolbar, { type ToolbarSelection } from './SelectionToolbar'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl as string

export interface PageAnchor { page: number; rects: PdfRect[] }
export interface DocumentPaneHandle {
  snapshot: () => ViewState
  restore: (state: ViewState) => void
  locate: (anchor: PageAnchor) => void
}

const DocumentPane = forwardRef<DocumentPaneHandle, {
  paperId: number; fileId: number; title: string; initialAnchor?: PageAnchor | null
  onCitation?: (marker: CitationMarker) => void
  onSelection?: (selection: TextSelection, action: SelectionAction) => void
  viewScope?: string
}>(({ paperId, fileId, title, initialAnchor, onCitation, onSelection, viewScope = 'document' }, ref) => {
  const [view, setView] = useState<ViewState>(() => ({ ...loadView(paperId, fileId, viewScope),
    ...(initialAnchor ? { page: initialAnchor.page, scrollTop: 0, scrollLeft: 0 } : {}) }))
  const [anchor, setAnchor] = useState<PageAnchor | null>(initialAnchor ?? null)
  const [pages, setPages] = useState(0)
  const [width, setWidth] = useState(600)
  const [markers, setMarkers] = useState<CitationMarker[]>([])
  const [citationMessage, setCitationMessage] = useState<string | null>(null)
  const [pageError, setPageError] = useState(false)
  const [layoutVersion, setLayoutVersion] = useState(0)
  const [selected, setSelected] = useState<ToolbarSelection | null>(null)
  const [pan, setPan] = useState(false)
  const [findResults, setFindResults] = useState<PageAnchor[]>([])
  const [finding, setFinding] = useState(false)
  const [findMessage, setFindMessage] = useState<string | null>(null)
  const drag = useRef<{ x: number; y: number; left: number; top: number } | null>(null)
  const searchRequest = useRef<AbortController | null>(null)
  const stage = useRef<HTMLDivElement>(null)
  const pageWrap = useRef<HTMLDivElement>(null)
  const current = useRef(view)
  const pending = useRef<ViewState | PageAnchor | null>(initialAnchor ?? view)
  const rendered = useRef<{ page: number; width: number } | null>(null)
  const focusAfterMove = useRef(false)
  current.current = view
  useEffect(() => {
    const escape = (event: KeyboardEvent) => { if (event.key === 'Escape') setSelected(null) }
    document.addEventListener('keydown', escape)
    return () => { document.removeEventListener('keydown', escape); searchRequest.current?.abort() }
  }, [])
  const captureSelection = () => {
    if (pan || !onSelection || !stage.current) return
    const selection = window.getSelection()
    if (!selection || selection.isCollapsed || !selection.rangeCount) return
    const range = selection.getRangeAt(0)
    const start = range.startContainer.nodeType === Node.ELEMENT_NODE ? range.startContainer as Element : range.startContainer.parentElement
    if (!start?.closest('.textLayer') || !stage.current.contains(range.commonAncestorContainer)) return
    const text = selection.toString().trim()
    if (text.length < 2 || text.length > 8000) return
    const bounds = range.getBoundingClientRect()
    setSelected({ value: { paper_id: paperId, file_id: fileId, page: view.page, text },
      left: Math.max(12, Math.min(window.innerWidth - 310, bounds.left)),
      top: Math.max(12, Math.min(window.innerHeight - 60, bounds.bottom + 8)) })
  }
  const findText = async (query: string) => {
    if (query.trim().length < 2) { setFindMessage('请输入至少两个字符'); return }
    searchRequest.current?.abort()
    const abort = new AbortController(); searchRequest.current = abort
    setFinding(true); setFindResults([]); setFindMessage(null)
    try {
      const result = await api.findInFile(paperId, fileId, query.trim(), abort.signal)
      if (!abort.signal.aborted) {
        setFindResults(result.locations); setFindMessage(result.locations.length ? `找到 ${result.locations.length} 个页内位置` : '未找到匹配文字')
        if (result.locations[0]) locate(result.locations[0])
      }
    } catch (e) { if (!abort.signal.aborted) setFindMessage(String(e)) }
    finally { if (!abort.signal.aborted) setFinding(false) }
  }

  const snapshot = () => ({ ...current.current, scrollTop: stage.current?.scrollTop ?? current.current.scrollTop,
    scrollLeft: stage.current?.scrollLeft ?? current.current.scrollLeft })
  const restore = (next: ViewState) => { focusAfterMove.current = true; pending.current = next; setAnchor(null); setView(next); setLayoutVersion(v => v + 1) }
  const locate = (next: PageAnchor) => {
    focusAfterMove.current = true; pending.current = next; setAnchor(next); setView(v => ({ ...v, page: next.page })); setLayoutVersion(v => v + 1)
  }
  useImperativeHandle(ref, () => ({ snapshot, restore, locate }))

  useEffect(() => {
    if (!stage.current) return
    const observer = new ResizeObserver(entries => setWidth(Math.max(240, entries[0].contentRect.width - 32)))
    observer.observe(stage.current)
    return () => observer.disconnect()
  }, [])
  useEffect(() => {
    const abort = new AbortController()
    if (onCitation) api.citationPage(paperId, view.page, fileId, abort.signal).then(result => {
      setMarkers(result.markers)
      setCitationMessage(result.warnings[0] ?? (result.markers.length ? null : '本页未识别到可点击的引用。'))
    }).catch(() => { if (!abort.signal.aborted) { setMarkers([]); setCitationMessage('引用识别暂不可用，仍可阅读原文。') } })
    return () => abort.abort()
  }, [paperId, fileId, view.page, onCitation])
  useEffect(() => {
    saveView(paperId, fileId, view, viewScope)
    return () => saveView(paperId, fileId, snapshot(), viewScope)
  }, [paperId, fileId, view, viewScope])

  const applyPending = useCallback(() => {
    const next = pending.current
    if (!next || !stage.current) return
    pending.current = null
    requestAnimationFrame(() => {
      if (!stage.current) return
      if ('scrollTop' in next) {
        stage.current.scrollTop = next.scrollTop; stage.current.scrollLeft = next.scrollLeft
      } else if (next.rects.length && pageWrap.current) {
        stage.current.scrollTop = Math.max(0, pageWrap.current.offsetTop
          + next.rects[0][1] * pageWrap.current.clientHeight - stage.current.clientHeight * .25)
      } else stage.current.scrollTop = 0
      if (focusAfterMove.current) {
        stage.current.focus({ preventScroll: true }); focusAfterMove.current = false
      }
    })
  }, [])
  const afterRender = () => {
    rendered.current = { page: view.page, width: width * view.zoom }
    setPageError(false)
    applyPending()
  }
  useEffect(() => {
    if (rendered.current?.page === view.page && rendered.current.width === width * view.zoom) applyPending()
  }, [layoutVersion, view.page, view.zoom, width, applyPending])
  const changePage = (page: number) => {
    pending.current = { ...view, page, scrollTop: 0, scrollLeft: 0 }
    setView(v => ({ ...v, page, scrollTop: 0, scrollLeft: 0 }))
  }

  return <section className="document-pane" aria-label={title}>
    <Typography.Text strong className="document-title">{title}</Typography.Text>
    <Space wrap className="document-toolbar">
      <Button aria-label="上一页" disabled={view.page <= 1} onClick={() => changePage(view.page - 1)}>←</Button>
      <InputNumber aria-label="页码" min={1} max={pages || undefined} value={view.page}
        onChange={value => value && changePage(value)} controls={false} style={{ width: 66 }} />
      <Typography.Text>/ {pages || '…'}</Typography.Text>
      <Button aria-label="下一页" disabled={!pages || view.page >= pages} onClick={() => changePage(view.page + 1)}>→</Button>
      <Select aria-label="缩放" value={view.zoom} style={{ width: 100 }}
        options={[.75, 1, 1.25, 1.5, 2].map(value => ({ value, label: `${Math.round(value * 100)}%` }))}
        onChange={zoom => {
          const previous = snapshot()
          const next = { ...previous, zoom, scrollTop: previous.scrollTop * zoom / previous.zoom,
            scrollLeft: previous.scrollLeft * zoom / previous.zoom }
          pending.current = next; setView(next)
        }} />
    </Space>
    <Space.Compact style={{ width: '100%', marginBottom: 8 }}>
      <Input.Search aria-label="在本文查找" placeholder="在本文查找文字并定位" maxLength={120} loading={finding} onSearch={query => void findText(query)} />
      <Segmented aria-label="指针模式" value={pan ? 'pan' : 'select'} options={[{ value: 'select', label: '选字' }, { value: 'pan', label: '拖动' }]}
        onChange={value => { setPan(value === 'pan'); setSelected(null) }} />
    </Space.Compact>
    {findMessage && <Typography.Text type="secondary">{findMessage} </Typography.Text>}
    {findResults.length > 1 && <Select aria-label="查找结果" placeholder="选择匹配位置" style={{ width: '100%', marginBottom: 8 }}
      options={findResults.map((hit, i) => ({ value: i, label: `第 ${hit.page} 页 · 位置 ${i + 1}` }))}
      onChange={index => locate(findResults[index])} />}
    {onCitation && <Typography.Paragraph className="citation-help" type="secondary">
      {citationMessage ?? '点击编号或作者—年份引用，也可使用 Tab 选择并按 Enter。'}
    </Typography.Paragraph>}
    {pageError && <Alert type="error" title="此页加载失败，可切换页码或重新打开论文。" />}
    <div className={`reader-stage document-stage${pan ? ' pan-mode' : ''}`} ref={stage} tabIndex={-1} aria-label="论文页面滚动区域"
      onMouseUp={captureSelection} onKeyUp={captureSelection}
      onPointerDown={event => {
        if (!pan || event.button !== 0) return
        event.preventDefault(); event.currentTarget.setPointerCapture(event.pointerId)
        drag.current = { x: event.clientX, y: event.clientY, left: event.currentTarget.scrollLeft, top: event.currentTarget.scrollTop }
      }} onPointerMove={event => {
        if (!drag.current || !pan) return
        event.currentTarget.scrollLeft = drag.current.left - event.clientX + drag.current.x
        event.currentTarget.scrollTop = drag.current.top - event.clientY + drag.current.y
      }} onPointerUp={() => { drag.current = null }} onPointerCancel={() => { drag.current = null }} onScroll={() => {
      setSelected(null)
      if (!stage.current) return
      current.current = { ...current.current, scrollTop: stage.current.scrollTop, scrollLeft: stage.current.scrollLeft }
      saveView(paperId, fileId, current.current, viewScope)
    }}>
      <div className="reader-page-wrap" ref={pageWrap} style={{ width: width * view.zoom }}>
        <Document file={api.paperFileUrl(paperId, fileId)} onLoadSuccess={({ numPages }) => {
          setPages(numPages)
          if (current.current.page > numPages) changePage(numPages)
        }} loading={<Spin />} error={<Alert type="error" title="PDF 加载失败，请检查原文件是否可用。" />}>
          <Page pageNumber={view.page} width={width * view.zoom} renderTextLayer renderAnnotationLayer={false}
            onRenderSuccess={afterRender} onRenderError={() => setPageError(true)} />
        </Document>
        {anchor?.page === view.page && anchor.rects.map((rect, i) => <div key={i} className="evidence-mark"
          style={{ left: `${rect[0] * 100}%`, top: `${rect[1] * 100}%`, width: `${(rect[2] - rect[0]) * 100}%`, height: `${(rect[3] - rect[1]) * 100}%` }} />)}
        {onCitation && markers.map(marker => marker.page === view.page && marker.rects.map((rect, i) =>
          <button key={`${marker.id}:${i}`} className="citation-marker" disabled={pan} aria-label={`查看引用 ${marker.label}`}
            title={`查看参考文献 ${marker.label}`} onClick={() => onCitation(marker)}
            style={{ left: `${rect[0] * 100}%`, top: `${rect[1] * 100}%`, width: `${(rect[2] - rect[0]) * 100}%`, height: `${(rect[3] - rect[1]) * 100}%` }} />))}
      </div>
    </div>
    {selected && onSelection && <SelectionToolbar selection={selected} onClose={() => setSelected(null)}
      onAction={(value, action) => { onSelection(value, action); setSelected(null) }} />}
  </section>
})
export default DocumentPane
