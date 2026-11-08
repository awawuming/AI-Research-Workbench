// PDF 阅读器（P2）：react-pdf 渲染 + Word 式荧光笔高亮（证据矩形，仅当前页显示）
import { Button, Modal, Space, Spin, Typography } from 'antd'
import { LeftOutlined, RightOutlined } from '@ant-design/icons'
import { Document, Page, pdfjs } from 'react-pdf'
import 'react-pdf/dist/Page/TextLayer.css'
import 'react-pdf/dist/Page/AnnotationLayer.css'
import workerUrl from 'pdfjs-dist/build/pdf.worker.min.mjs?url'
import { useEffect, useRef, useState } from 'react'
import { api } from './api'

pdfjs.GlobalWorkerOptions.workerSrc = workerUrl as string

export interface Highlight {
  page: number
  rects: [number, number, number, number][] // 归一化 0-1（相对页面左上角）
}

export default function PdfReader({ paperId, open, onClose, highlight }: {
  paperId: number | null
  open: boolean
  onClose: () => void
  highlight: Highlight | null
}) {
  const [numPages, setNumPages] = useState(0)
  const [page, setPage] = useState(1)
  const markRef = useRef<HTMLDivElement | null>(null)

  useEffect(() => {
    if (highlight && open) setPage(highlight.page)
  }, [highlight, open])

  const pageWrapStyle = {
    width: 760,
    boxShadow: '0 1px 4px rgba(0,0,0,0.18)',
    background: '#fff',
  }

  return (
    <Modal open={open} onCancel={onClose} width={880} footer={null}
      title="论文阅读（证据高亮）">
      <Space style={{ marginBottom: 8 }}>
        <Button icon={<LeftOutlined />} disabled={page <= 1}
          onClick={() => setPage(page - 1)} />
        <Typography.Text strong style={{ fontFamily: 'Georgia, serif', minWidth: 64, textAlign: 'center', display: 'inline-block' }}>
          {page} / {numPages || '…'}
        </Typography.Text>
        <Button icon={<RightOutlined />} disabled={numPages > 0 && page >= numPages}
          onClick={() => setPage(page + 1)} />
        {highlight && highlight.page === page && (
          <Typography.Text type="warning">本页含定位证据（黄色荧光）</Typography.Text>
        )}
        {highlight && highlight.page !== page && (
          <Button size="small" type="link"
            onClick={() => setPage(highlight.page)}>
            跳回证据页（第 {highlight.page} 页）
          </Button>
        )}
      </Space>
      <div className="reader-stage">
        <div className="reader-page-wrap" style={pageWrapStyle}>
          <Document file={paperId ? api.paperFileUrl(paperId) : undefined}
            onLoadSuccess={({ numPages: n }) => setNumPages(n)}
            loading={<Spin style={{ display: 'block', margin: 48 }} />}
            error={<Typography.Text type="danger">PDF 加载失败，请查看后端日志</Typography.Text>}>
            <Page pageNumber={page} width={760}
              renderTextLayer renderAnnotationLayer={false}
              onRenderSuccess={() => {
                // 跳页后把荧光标记滚进视野中央
                if (highlight?.page === page) {
                  requestAnimationFrame(() =>
                    markRef.current?.scrollIntoView({ block: 'center', behavior: 'smooth' }))
                }
              }} />
          </Document>
          {/* Word 式荧光笔：multiply 混合让文字透出黄色底 */}
          {highlight?.page === page && highlight.rects.map((r, i) => (
            <div key={i} ref={i === 0 ? markRef : undefined} className="evidence-mark" style={{
              left: `${r[0] * 100}%`, top: `${r[1] * 100}%`,
              width: `${(r[2] - r[0]) * 100}%`, height: `${(r[3] - r[1]) * 100}%`,
            }} />
          ))}
        </div>
      </div>
    </Modal>
  )
}
