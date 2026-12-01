// PDF 阅读器（P2）：react-pdf 渲染 + Word 式荧光笔高亮（证据矩形，仅当前页显示）
import { Button, Modal, Space, Spin, Typography } from 'antd'
import { LeftOutlined, RightOutlined } from '@ant-design/icons'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import ReadingCardPanel from './ReadingCardPanel'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl as string

export interface Highlight {
  page: number
  fileId?: number
  rects: [number, number, number, number][] // 归一化 0-1（相对页面左上角）
}

export default function PdfReader({ paperId, open, onClose, highlight }: {
  paperId: number | null
  open: boolean
  onClose: () => void
  highlight: Highlight | null
}) {
  const [numPages, setNumPages] = useState(0)
  const [page, setPage] = useState(highlight?.page ?? 1)
  const markRef = useRef<HTMLDivElement | null>(null)
  const stageRef = useRef<HTMLDivElement | null>(null)
  const [width, setWidth] = useState(640)
  const [dirty, setDirty] = useState(false)
  const [selection, setSelection] = useState(highlight)
  const [locateError, setLocateError] = useState<string | null>(null)
  useEffect(() => {
    if (!stageRef.current) return
    const observer = new ResizeObserver(entries => setWidth(Math.max(240, entries[0].contentRect.width - 32)))
    observer.observe(stageRef.current)
    return () => observer.disconnect()
  }, [])
  const close = () => {
    if (dirty) Modal.confirm({ title: '阅读卡片尚未保存，确定关闭？',
      content: '关闭会丢弃本次修改。', onOk: onClose, okText: '丢弃并关闭', cancelText: '继续编辑' })
    else onClose()
  }
  const jumpEvidence = async (chunkId: number, fallbackPage: number) => {
    if (!paperId) return
    try {
      const loc = await api.locateChunk(paperId, chunkId)
      const first = loc.locations[0]
      setSelection({ page: first?.page ?? fallbackPage, rects: first?.rects ?? [], fileId: loc.paper_file_id })
      setPage(first?.page ?? fallbackPage); setLocateError(null)
    } catch (e) { setLocateError(String(e)) }
  }

  const pageWrapStyle = {
    width,
    boxShadow: '0 1px 4px rgba(0,0,0,0.18)',
    background: '#fff',
  }

  return (
    <Modal open={open} onCancel={close} width="96vw" footer={null} maskClosable={false}
      title="论文阅读 · 原文、问答与我的笔记">
      <div className="reading-workspace">
      <section className="reading-original">
      <Space style={{ marginBottom: 8 }}>
        <Button icon={<LeftOutlined />} disabled={page <= 1}
          onClick={() => setPage(page - 1)} />
        <Typography.Text strong style={{ fontFamily: 'Georgia, serif', minWidth: 64, textAlign: 'center', display: 'inline-block' }}>
          {page} / {numPages || '…'}
        </Typography.Text>
        <Button icon={<RightOutlined />} disabled={numPages > 0 && page >= numPages}
          onClick={() => setPage(page + 1)} />
        {selection && selection.page === page && (
          <Typography.Text type="warning">本页含定位证据（黄色荧光）</Typography.Text>
        )}
        {selection && selection.page !== page && (
          <Button size="small" type="link"
            onClick={() => setPage(selection.page)}>
            跳回证据页（第 {selection.page} 页）
          </Button>
        )}
      </Space>
      {selection?.fileId && <Typography.Paragraph type="secondary">正在阅读证据对应的 PDF 文件版本 #{selection.fileId}</Typography.Paragraph>}
      {locateError && <Typography.Paragraph type="danger">证据定位失败：{locateError}</Typography.Paragraph>}
      <div className="reader-stage" ref={stageRef}>
        <div className="reader-page-wrap" style={pageWrapStyle}>
          <Document key={selection?.fileId ?? 'current'} file={paperId ? api.paperFileUrl(paperId, selection?.fileId) : undefined}
            onLoadSuccess={({ numPages: n }) => setNumPages(n)}
            loading={<Spin style={{ display: 'block', margin: 48 }} />}
            error={<Typography.Text type="danger">PDF 加载失败，请查看后端日志</Typography.Text>}>
            <Page pageNumber={page} width={width}
              renderTextLayer renderAnnotationLayer={false}
              onRenderSuccess={() => {
                // 跳页后把荧光标记滚进视野中央
                if (selection?.page === page) {
                  requestAnimationFrame(() =>
                    markRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }))
                }
              }} />
          </Document>
          {/* Word 式荧光笔：multiply 混合让文字透出黄色底 */}
          {selection?.page === page && selection.rects.map((r, i) => (
            <div key={i} ref={i === 0 ? markRef : undefined} className="evidence-mark" style={{
              left: `${r[0] * 100}%`, top: `${r[1] * 100}%`,
              width: `${(r[2] - r[0]) * 100}%`, height: `${(r[3] - r[1]) * 100}%`,
            }} />
          ))}
        </div>
      </div>
      </section>
      <aside className="reading-notes">
        {paperId && <ReadingCardPanel key={paperId} paperId={paperId}
          onJumpEvidence={jumpEvidence} onDirtyChange={setDirty} />}
      </aside>
      </div>
    </Modal>
  )
}
