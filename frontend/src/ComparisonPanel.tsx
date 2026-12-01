import { Alert, Button, Modal, Select, Space, Spin, Typography } from 'antd'
import { useState } from 'react'
import { api, CARD_FIELDS, type CardField, type ComparisonCard, type Paper } from './api'

export default function ComparisonPanel({ open, onClose, papers }: {
  open: boolean; onClose: () => void; papers: Paper[]
}) {
  const [ids, setIds] = useState<number[]>([])
  const [rows, setRows] = useState<ComparisonCard[]>([])
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const load = async () => {
    if (ids.length < 2 || busy) return
    setBusy(true); setError(null); setRows([])
    try { setRows((await api.compareCards(ids)).items) }
    catch (e) { setError(String(e)) }
    finally { setBusy(false) }
  }
  return <Modal open={open} onCancel={onClose} width="94vw" footer={null} title="论文阅读对比">
    <Typography.Paragraph type="secondary">从当前列表选择 2–10 篇论文。仅使用已保存的个人笔记，空项保留为未填写。</Typography.Paragraph>
    <Space wrap style={{ marginBottom: 16 }}>
      <Select disabled={busy} mode="multiple" value={ids} onChange={next => {
        setIds(next); setRows([]); setError(null); setBusy(false)
      }} maxCount={10} style={{ minWidth: 280, maxWidth: '100%' }}
        placeholder="选择 ViT、DeiT、Swin 等论文" optionFilterProp="label"
        options={papers.map(p => ({ value: p.id, label: p.display_title }))} />
      <Button onClick={load} loading={busy} disabled={ids.length < 2}>加载 / 刷新对比</Button>
      <Button href={api.comparisonExportUrl(ids)} disabled={!rows.length || busy}>导出对比 Markdown</Button>
    </Space>
    {error && <Alert type="error" message={error} />}
    {busy ? <Spin /> : rows.length > 0 && <div style={{ overflowX: 'auto' }}>
      <table className="reading-comparison">
        <thead><tr><th>阅读维度</th>{rows.map(row => <th key={row.paper_id}>
          {row.url ? <a href={row.url} target="_blank" rel="noreferrer">{row.title}</a> : row.title}
        </th>)}</tr></thead>
        <tbody>{Object.entries(CARD_FIELDS).map(([field, label]) => <tr key={field}>
          <th>{label}</th>{rows.map(row => <td key={row.paper_id}>
            {row.notes[field as CardField] || '未填写'}
          </td>)}
        </tr>)}</tbody>
      </table>
    </div>}
  </Modal>
}
