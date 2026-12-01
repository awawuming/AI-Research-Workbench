import { Alert, Button, Modal, Spin, Tabs } from 'antd'
import { useCallback, useEffect, useRef, useState } from 'react'
import { api, type CitationMarker, type PdfRect } from './api'
import DocumentPane, { type DocumentPaneHandle } from './DocumentPane'
import CitationWorkspace from './CitationWorkspace'
import ReadingCardPanel from './ReadingCardPanel'
import type { ViewState } from './readingState'

export interface Highlight { page: number; fileId?: number; rects: PdfRect[] }

export default function PdfReader({ paperId, open, onClose, highlight }: {
  paperId: number | null; open: boolean; onClose: () => void; highlight: Highlight | null
}) {
  const [fileId, setFileId] = useState<number | null>(highlight?.fileId ?? null)
  const [initialAnchor, setInitialAnchor] = useState(highlight)
  const [dirty, setDirty] = useState(false)
  const [tab, setTab] = useState('notes')
  const [citation, setCitation] = useState<{ marker: CitationMarker; number: number } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const source = useRef<DocumentPaneHandle>(null)
  const origin = useRef<ViewState | null>(null)

  useEffect(() => {
    if (!paperId || fileId) return
    const abort = new AbortController()
    api.readerFile(paperId, abort.signal).then(page => setFileId(page.paper_file_id))
      .catch(e => { if (!abort.signal.aborted) setError(String(e)) })
    return () => abort.abort()
  }, [paperId, fileId])
  const close = () => {
    if (dirty) Modal.confirm({ title: '阅读卡片尚未保存，确定关闭？',
      content: '关闭会丢弃本次修改。', onOk: onClose, okText: '丢弃并关闭', cancelText: '继续编辑' })
    else onClose()
  }
  const openCitation = useCallback((marker: CitationMarker) => {
    origin.current = source.current?.snapshot() ?? null
    setCitation({ marker, number: marker.numbers[0] }); setTab('references')
  }, [])
  const returnToCitation = () => {
    if (origin.current) source.current?.restore(origin.current)
  }
  const jumpEvidence = async (chunkId: number, page: number) => {
    if (!paperId) return
    try {
      const loc = await api.locateChunk(paperId, chunkId)
      const first = loc.locations[0]
      const anchor = { page: first?.page ?? page, rects: first?.rects ?? [], fileId: loc.paper_file_id }
      if (loc.paper_file_id === fileId) source.current?.locate(anchor)
      else {
        setInitialAnchor(anchor); setFileId(loc.paper_file_id)
        setCitation(null); origin.current = null
      }
      setError(first ? null : '已跳到证据页，未找到精确文字位置。')
    } catch (e) { setError(String(e)) }
  }

  return <Modal open={open} onCancel={close} width="96vw" footer={null} maskClosable={false}
    title="论文阅读 · 原文与参考文献对照">
    {error && <Alert type="warning" title={error} action={!fileId && <Button onClick={() => {
      setError(null)
      if (paperId) api.readerFile(paperId).then(result => setFileId(result.paper_file_id)).catch(e => setError(String(e)))
    }}>重试</Button>} />}
    <div className="reading-workspace">
      <div className="reading-original">
        {paperId && fileId ? <DocumentPane key={`${paperId}:${fileId}`} ref={source}
          paperId={paperId} fileId={fileId} title="主论文" initialAnchor={initialAnchor} onCitation={openCitation} />
          : !error && <Spin />}
      </div>
      <aside className="reading-notes">
        <Tabs activeKey={tab} onChange={setTab} destroyOnHidden={false} items={[
          { key: 'notes', label: '我的阅读卡片', forceRender: true, children: paperId &&
            <ReadingCardPanel key={paperId} paperId={paperId} onJumpEvidence={jumpEvidence} onDirtyChange={setDirty} /> },
          { key: 'references', label: '引用追踪', children: citation && paperId && fileId
            ? <CitationWorkspace key={`${fileId}:${citation.marker.id}:${citation.number}`} paperId={paperId} fileId={fileId}
                marker={citation.marker} number={citation.number}
                onNumber={number => setCitation(c => c ? { ...c, number } : c)} onReturn={returnToCitation} />
            : <Alert type="info" title="点击主论文正文中的 [编号] 引用，即可在这里匹配参考文献并对照阅读。" /> },
        ]} />
      </aside>
    </div>
  </Modal>
}
