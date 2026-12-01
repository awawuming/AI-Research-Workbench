import { Alert, Button, Input, Popconfirm, Space, Typography } from 'antd'
import { useCallback, useEffect, useState } from 'react'
import { api, type ResearchAnnotation } from './api'

export default function AnnotationsPanel({ ownerId, revision, onLocate, onDirtyChange }: {
  ownerId: number; revision: number; onLocate: (note: ResearchAnnotation) => void
  onDirtyChange?: (dirty: boolean) => void
}) {
  const [notes, setNotes] = useState<ResearchAnnotation[]>([])
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<number | null>(null)
  const [text, setText] = useState('')
  const [editingRevision, setEditingRevision] = useState(1)
  useEffect(() => {
    onDirtyChange?.(editing !== null)
    const warn = (event: BeforeUnloadEvent) => { if (editing !== null) { event.preventDefault(); event.returnValue = '' } }
    window.addEventListener('beforeunload', warn)
    return () => window.removeEventListener('beforeunload', warn)
  }, [editing, onDirtyChange])
  const load = useCallback(() => api.annotations(ownerId).then(setNotes).catch(e => setError(String(e))), [ownerId])
  useEffect(() => { void load() }, [ownerId, revision, load])
  const save = async (note: ResearchAnnotation) => {
    try { await api.editAnnotation(note.id, text, editingRevision); setEditing(null); setError(null); await load() }
    catch (e) { setError(String(e)) }
  }
  return <section aria-label="证据与批注">
    <Space><Typography.Text strong>跨论文证据夹</Typography.Text>
      <Button size="small" onClick={() => void load()}>刷新</Button>
      <Button size="small" href={api.notesExportUrl(ownerId)}>导出笔记</Button></Space>
    <Typography.Paragraph type="secondary">原文快照与我的理解分别保存，定位会打开记录时的文件版本。</Typography.Paragraph>
    {error && <Alert title={error} type="warning" />}
    {!notes.length && <Typography.Paragraph>选中文字点击“加笔记”，或收藏引用追踪中的候选段落。</Typography.Paragraph>}
    {notes.map(note => <article key={note.id} className="source-snippet">
      <Button type="link" size="small" onClick={() => onLocate(note)}>定位原文 · 第 {note.page} 页 · 文件版本 {note.paper_file_id}</Button>
      <Typography.Paragraph ellipsis={{ rows: 3, expandable: true }}>{note.quote}</Typography.Paragraph>
      {editing === note.id ? <>
        <Input.TextArea aria-label="编辑批注" rows={4} maxLength={20000} value={text} onChange={e => setText(e.target.value)} />
        <Space><Button onClick={() => void save(note)}>保存批注</Button><Button onClick={() => setEditing(null)}>取消编辑</Button></Space>
      </> : <>
        <Typography.Paragraph className="personal-note">{note.note || '（尚未填写自己的理解）'}</Typography.Paragraph>
        <Space><Button size="small" onClick={() => { setText(note.note); setEditingRevision(note.revision); setEditing(note.id) }}>编辑</Button>
          <Popconfirm title="删除这条批注？" onConfirm={async () => { await api.deleteAnnotation(note.id); await load() }}>
            <Button size="small" danger>删除</Button>
          </Popconfirm></Space>
      </>}
    </article>)}
  </section>
}
