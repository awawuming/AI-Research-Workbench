import { Alert, Button, Input, Modal, Select, Space, Spin, Tabs, Typography } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type AnalysisSource, type CitationMarker, type CitationMatch, type PdfRect, type ResearchAnnotation, type SelectionAction, type TextSelection } from './api'
import DocumentPane, { type DocumentPaneHandle, type PageAnchor } from './DocumentPane'
import CitationWorkspace from './CitationWorkspace'
import ReadingCardPanel from './ReadingCardPanel'
import AnalysisPanel, { type OpenPaper } from './AnalysisPanel'
import AnnotationsPanel from './AnnotationsPanel'
import ModelSettings from './ModelSettings'
import type { ViewState } from './readingState'
import { loadWorkspace, saveWorkspace } from './readingState'

export interface Highlight { page: number; fileId?: number; rects: PdfRect[] }
const docKey = (paper: OpenPaper) => `${paper.paper_id}:${paper.file_id}`

export default function PdfReader({ paperId, open, onClose, highlight, onOpenSettings }: {
  paperId: number | null; open: boolean; onClose: () => void; highlight: Highlight | null; onOpenSettings?: () => void
}) {
  const [fileId, setFileId] = useState<number | null>(highlight?.fileId ?? null)
  const [dirty, setDirty] = useState(false)
  const [annotationDirty, setAnnotationDirty] = useState(false)
  const [tab, setTab] = useState('analysis')
  const [citation, setCitation] = useState<{ marker: CitationMarker; number: number } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [restoredWorkspace] = useState(() => loadWorkspace(paperId ?? 0))
  const [docs, setDocs] = useState<OpenPaper[]>(restoredWorkspace.documents)
  const [active, setActive] = useState<string | null>(restoredWorkspace.active)
  const [pinned, setPinned] = useState<string | null>(restoredWorkspace.pinned)
  const [library, setLibrary] = useState<{ id: number; title: string }[]>([])
  const [libraryQuery, setLibraryQuery] = useState('')
  const [launch, setLaunch] = useState<{ id: number; mode: 'explain' | 'question'; selection: TextSelection } | undefined>()
  const [noteSelection, setNoteSelection] = useState<TextSelection | null>(null)
  const [note, setNote] = useState('')
  const [savingNote, setSavingNote] = useState(false)
  const [notesRevision, setNotesRevision] = useState(0)
  const [settingsOpen, setSettingsOpen] = useState(false)
  const [navigation, setNavigation] = useState<{ key: string; anchor: PageAnchor; id: number } | null>(null)
  const source = useRef<DocumentPaneHandle>(null)
  const dock = useRef<DocumentPaneHandle>(null)
  const pin = useRef<DocumentPaneHandle>(null)
  const origin = useRef<ViewState | null>(null)
  const appliedNavigation = useRef<number | null>(null)
  useEffect(() => {
    if (paperId) saveWorkspace(paperId, { documents: docs, active, pinned })
  }, [paperId, docs, active, pinned])

  useEffect(() => {
    if (!paperId || fileId) return
    const abort = new AbortController()
    api.readerFile(paperId, abort.signal).then(page => setFileId(page.paper_file_id))
      .catch(e => { if (!abort.signal.aborted) setError(String(e)) })
    return () => abort.abort()
  }, [paperId, fileId])
  useEffect(() => {
    let live = true
    const timer = setTimeout(() => {
      api.listPapers({ q: libraryQuery, page_size: 100 }).then(result => {
        if (live) setLibrary(result.items.filter(p => p.has_file).map(p => ({ id: p.id, title: p.display_title })))
      }).catch(() => {})
    }, 200)
    return () => { live = false; clearTimeout(timer) }
  }, [libraryQuery])
  useEffect(() => {
    if (!navigation || appliedNavigation.current === navigation.id) return
    const target = navigation.key === pinned && pinned !== active ? pin.current : navigation.key === active ? dock.current : null
    if (target) { target.locate(navigation.anchor); appliedNavigation.current = navigation.id }
  }, [navigation, active, pinned])
  const close = () => {
    if (dirty || annotationDirty) Modal.confirm({ title: '笔记尚未保存，确定关闭？',
      content: '关闭会丢弃本次修改。', onOk: onClose, okText: '丢弃并关闭', cancelText: '继续编辑' })
    else onClose()
  }
  const openCitation = useCallback((marker: CitationMarker) => {
    origin.current = source.current?.snapshot() ?? null
    setCitation({ marker, number: marker.numbers[0] ?? 0 }); setTab('references')
  }, [])
  const openDocument = useCallback((paper: CitationMatch) => {
    if (!paper.paper_file_id) return
    const next = { paper_id: paper.paper_id, file_id: paper.paper_file_id, title: paper.title }
    const key = docKey(next)
    setDocs(previous => previous.some(p => docKey(p) === key) ? previous : [...previous.slice(-7), next])
    setActive(key)
  }, [])
  const locateDocument = useCallback((paper: CitationMatch, anchor: PageAnchor) => {
    if (!paper.paper_file_id) return
    const key = `${paper.paper_id}:${paper.paper_file_id}`
    openDocument(paper)
    setNavigation({ key, anchor, id: performance.now() })
  }, [openDocument])
  const onSelection = useCallback((selection: TextSelection, action: SelectionAction) => {
    if (action === 'note') { setNoteSelection(selection); setNote('') }
    else { setLaunch({ id: performance.now(), mode: action, selection }); setTab('analysis') }
  }, [])
  const locateSource = (sourceInfo: AnalysisSource) => {
    if (sourceInfo.paper_id === paperId && sourceInfo.paper_file_id === fileId) {
      source.current?.locate({ page: sourceInfo.page, rects: sourceInfo.rects })
    } else {
      locateDocument({ paper_id: sourceInfo.paper_id, paper_file_id: sourceInfo.paper_file_id,
        title: sourceInfo.paper_title, basis: 'title', url: null }, { page: sourceInfo.page, rects: sourceInfo.rects })
      setTab('documents')
    }
  }
  const jumpEvidence = async (chunkId: number, page: number) => {
    if (!paperId) return
    try {
      const loc = await api.locateChunk(paperId, chunkId), first = loc.locations[0]
      locateSource({ index: 0, paper_id: paperId, paper_title: '论文证据', paper_file_id: loc.paper_file_id,
        file_sha256: '', page: first?.page ?? page, rects: first?.rects ?? [], quote: loc.quote })
      setError(first ? null : '已跳到证据页，未找到精确文字位置。')
    } catch (e) { setError(String(e)) }
  }
  const saveSelection = async () => {
    if (!paperId || !noteSelection) return
    setSavingNote(true)
    try { await api.addAnnotation(paperId, { selection: noteSelection, note }); setNoteSelection(null); setNotesRevision(r => r + 1); setTab('annotations') }
    catch (e) { setError(String(e)) } finally { setSavingNote(false) }
  }
  const collect = async (chunkId: number) => {
    if (!paperId) return
    try { await api.addAnnotation(paperId, { chunk_id: chunkId }); setNotesRevision(r => r + 1); setError('候选段落已收藏到证据夹。') }
    catch (e) { setError(String(e)) }
  }
  const openFromLibrary = async (id: number) => {
    try {
      const file = await api.readerFile(id)
      openDocument({ paper_id: id, paper_file_id: file.paper_file_id, title: library.find(p => p.id === id)?.title ?? `论文 ${id}`, basis: 'title', url: null })
      setTab('documents')
    } catch (e) { setError(String(e)) }
  }
  const activeDoc = docs.find(p => docKey(p) === active)
  const pinnedDoc = docs.find(p => docKey(p) === pinned && docKey(p) !== active)
  const papers: OpenPaper[] = paperId && fileId ? [{ paper_id: paperId, file_id: fileId, title: '主论文' },
    ...docs.filter(p => p.paper_id !== paperId).filter((p, i, all) => all.findIndex(other => other.paper_id === p.paper_id) === i)] : docs
  const settings = () => onOpenSettings ? onOpenSettings() : setSettingsOpen(true)

  return <Modal open={open} onCancel={close} width="97vw" footer={null} maskClosable={false}
    title="Research Workbench · 论文、证据与分析">
    <div className="workspace-tools">
      <Select virtual={false} showSearch filterOption={false} aria-label="打开库内论文" value={undefined} placeholder="搜索并打开其他论文"
        style={{ minWidth: 260 }} onSearch={setLibraryQuery} options={library.map(p => ({ value: p.id, label: p.title }))}
        onChange={id => { if (id) void openFromLibrary(id) }} />
      <Button onClick={settings}>双 AI 设置</Button>
      <Typography.Text type="secondary">本地检索 · API 分析 · 版本化证据</Typography.Text>
    </div>
    {error && <Alert closable onClose={() => setError(null)} type="info" title={error} />}
    <div className={`reading-workspace${pinnedDoc ? ' three-documents' : ''}`}>
      <div className="reading-original">
        {paperId && fileId ? <DocumentPane key={`${paperId}:${fileId}`} ref={source}
          paperId={paperId} fileId={fileId} title="主论文" viewScope="primary" initialAnchor={highlight} onCitation={openCitation} onSelection={onSelection} />
          : !error && <Spin />}
      </div>
      <aside className="reading-notes">
        <Tabs activeKey={tab} onChange={setTab} destroyOnHidden={false} items={[
          { key: 'analysis', label: '分析', children: paperId && <AnalysisPanel key={launch?.id ?? 'default'} ownerId={paperId}
            papers={papers} launch={launch} onLocate={locateSource} onSettings={settings} /> },
          { key: 'notes', label: '阅读卡片', forceRender: true, children: paperId &&
            <ReadingCardPanel key={paperId} paperId={paperId} onJumpEvidence={jumpEvidence} onDirtyChange={setDirty} /> },
          { key: 'annotations', label: '证据夹', children: paperId && <AnnotationsPanel ownerId={paperId} revision={notesRevision} onDirtyChange={setAnnotationDirty}
            onLocate={(entry: ResearchAnnotation) => locateSource({ index: 0, paper_id: entry.source_paper_id,
              paper_title: `证据来源 ${entry.source_paper_id}`, paper_file_id: entry.paper_file_id, page: entry.page,
              quote: entry.quote, rects: entry.rects, file_sha256: '' })} /> },
          { key: 'documents', label: `文献 (${docs.length})`, children: docs.length ? null : <Typography.Paragraph>从库内打开论文，或点击正文引用。</Typography.Paragraph> },
          { key: 'references', label: '引用', children: citation && paperId && fileId
            ? <CitationWorkspace key={`${fileId}:${citation.marker.id}:${citation.number}`} paperId={paperId} fileId={fileId}
                marker={citation.marker} number={citation.number} onOpenDocument={openDocument} onLocateDocument={locateDocument}
                onCollect={chunkId => void collect(chunkId)} onNumber={number => setCitation(c => c ? { ...c, number } : c)}
                onReturn={() => { if (origin.current) source.current?.restore(origin.current) }} />
            : <Alert type="info" title="点击主论文正文的引用标记，查找参考文献及其相关段落。" /> },
        ]} />
        <div hidden={tab !== 'documents' && tab !== 'references'}>
          {docs.length > 0 && <>
            <Tabs type="editable-card" hideAdd activeKey={active ?? undefined} onChange={setActive} onEdit={(key, action) => {
              if (action === 'remove') {
                setDocs(previous => previous.filter(p => docKey(p) !== key))
                if (active === key) setActive(docs.find(p => docKey(p) !== key) ? docKey(docs.find(p => docKey(p) !== key)!) : null)
                if (pinned === key) setPinned(null)
              }
            }} items={docs.map(p => ({ key: docKey(p), label: p.title }))} />
            {activeDoc && <Button size="small" onClick={() => { setPinned(active); const other = docs.find(p => docKey(p) !== active); if (other) setActive(docKey(other)) }}>固定并排</Button>}
          </>}
          {activeDoc && <DocumentPane key={active} ref={dock} paperId={activeDoc.paper_id} fileId={activeDoc.file_id}
            title={activeDoc.title} onSelection={onSelection} />}
        </div>
      </aside>
      {pinnedDoc && <aside className="pinned-paper"><Space><Typography.Text strong>固定论文</Typography.Text>
        <Button size="small" onClick={() => setPinned(null)}>取消固定</Button></Space>
        <DocumentPane key={pinned} ref={pin} paperId={pinnedDoc.paper_id} fileId={pinnedDoc.file_id} title={pinnedDoc.title} onSelection={onSelection} />
      </aside>}
    </div>
    <Modal open={!!noteSelection} title="保存原文与我的笔记" okText="保存笔记" cancelText="取消" onCancel={() => setNoteSelection(null)} onOk={() => void saveSelection()} confirmLoading={savingNote}>
      <Typography.Paragraph>{noteSelection?.text}</Typography.Paragraph>
      <Input.TextArea aria-label="新批注" rows={5} maxLength={20000} value={note} onChange={e => setNote(e.target.value)} placeholder="写下自己的理解；原文将另存为证据快照" />
    </Modal>
    {!onOpenSettings && <ModelSettings open={settingsOpen} onClose={() => setSettingsOpen(false)} />}
  </Modal>
}
