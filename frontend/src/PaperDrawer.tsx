// 论文详情抽屉：元数据（含溯源徽标/锁定/影子建议）+ 解析/阅读 + 带证据问答
import {
  Button, Descriptions, Drawer, Form, Input, InputNumber, Popconfirm, Select,
  Space, Tag, Tooltip, Typography, App as AntApp,
} from 'antd'
import { FileTextOutlined, ReloadOutlined, StarFilled, StarOutlined } from '@ant-design/icons'
import { useEffect, useState } from 'react'
import { api, type PaperDetail, type ProvenanceEntry } from './api'
import AskPanel from './AskPanel'
import type { Highlight } from './PdfReader'

const PROV_COLOR: Record<string, string> = {
  manual: 'gold', crossref: 'blue', arxiv: 'geekblue',
  openalex: 'cyan', heuristic: 'default',
}

function ProvenanceTag({ prov }: { prov?: ProvenanceEntry }) {
  if (!prov) return null
  return (
    <Tooltip title={`来源 ${prov.source}${prov.fetched_at ? ` · ${prov.fetched_at.slice(0, 19)}` : ''}`}>
      <Tag color={PROV_COLOR[prov.source] ?? 'default'} style={{ marginLeft: 6 }}>
        {prov.source}{prov.confidence ? `·${prov.confidence}` : ''}
      </Tag>
    </Tooltip>
  )
}

export default function PaperDrawer({ paperId, onClose, onChanged, onOpenReader }: {
  paperId: number | null; onClose: () => void; onChanged: () => void
  onOpenReader: (paperId: number, highlight: Highlight | null) => void
}) {
  const { message } = AntApp.useApp()
  const [detail, setDetail] = useState<PaperDetail | null>(null)
  const [form] = Form.useForm()
  const [saving, setSaving] = useState(false)
  const [allTopics, setAllTopics] = useState<{ id: number; name: string }[]>([])
  const [docInfo, setDocInfo] = useState<Awaited<ReturnType<typeof api.getDocument>> | null>(null)

  const load = async () => {
    if (paperId == null) return
    const d = await api.getPaper(paperId)
    setDetail(d)
    setDocInfo(await api.getDocument(paperId).catch(() => null))
    form.setFieldsValue({
      title: d.metadata_row?.title ?? '',
      year: d.metadata_row?.year,
      venue: d.metadata_row?.venue ?? '',
      abstract: d.metadata_row?.abstract ?? '',
    })
  }

  const jumpEvidence = async (chunkId: number, page: number) => {
    if (!detail) return
    let hl: Highlight
    try {
      const loc = await api.locateChunk(detail.id, chunkId)
      const first = loc.locations[0]
      hl = { page: first?.page ?? page, rects: first?.rects ?? [], fileId: loc.paper_file_id }
    } catch {
      hl = { page, rects: [] }
    }
    onOpenReader(detail.id, hl)
  }

  useEffect(() => { load().catch((e) => message.error(String(e))) }, [paperId]) // eslint-disable-line
  useEffect(() => { api.listTopics().then(setAllTopics) }, [paperId]) // eslint-disable-line

  if (!detail) return <Drawer open={paperId != null} onClose={onClose} width={640}><Typography.Text type="secondary">加载中…</Typography.Text></Drawer>

  const meta = detail.metadata_row
  const locked = new Set(meta?.locked_fields ?? [])
  const suggested = Object.entries(meta?.suggested_fields ?? {})

  const saveManual = async () => {
    const v = await form.validateFields()
    setSaving(true)
    try {
      const body: Record<string, unknown> = {}
      if (v.title !== (meta?.title ?? '')) body.title = v.title
      if (v.year !== (meta?.year ?? null)) body.year = v.year
      if (v.venue !== (meta?.venue ?? '')) body.venue = v.venue
      if (v.abstract !== (meta?.abstract ?? '')) body.abstract = v.abstract
      if (Object.keys(body).length === 0) { message.info('没有修改'); return }
      await api.patchMetadata(detail.id, body)
      message.success('已保存（人工修正字段会被锁定，外部数据永不覆盖）')
      await load(); onChanged()
    } finally { setSaving(false) }
  }

  const actSuggestion = async (field: string, action: 'accept' | 'reject') => {
    await api.actSuggestion(detail.id, field, action)
    await load(); onChanged()
  }

  const setStatus = async (status: string) => { await api.patchPaper(detail.id, { status }); await load(); onChanged() }
  const toggleStar = async () => { await api.patchPaper(detail.id, { starred: !detail.starred }); await load(); onChanged() }

  const toggleTopic = async (topicId: number, checked: boolean) => {
    if (checked) await api.addPapersToTopic(topicId, [detail.id])
    else await api.removePaperFromTopic(topicId, detail.id)
    await load(); onChanged()
  }

  const currentVer = detail.versions.find((v) => v.is_current)

  return (
    <Drawer open={paperId != null} onClose={onClose} width={680}
      title={
        <Space>
          <Button type="text" size="small" onClick={toggleStar}
            icon={detail.starred ? <StarFilled style={{ color: '#faad14' }} /> : <StarOutlined />} />
          <span style={{ maxWidth: 420, overflow: 'hidden', textOverflow: 'ellipsis' }}>
            {detail.display_title}
          </span>
        </Space>
      }
      extra={
        <Space>
          <Select value={detail.status} onChange={setStatus} style={{ width: 110 }}
            options={[{ value: 'unread', label: '未读' }, { value: 'skimming', label: '略读' },
              { value: 'deep_read', label: '精读' }, { value: 'archived', label: '归档' }]} />
          <Tooltip title="重新跑元数据任务">
            <Button icon={<ReloadOutlined />} onClick={async () => {
              const r = await api.refreshMetadata(detail.id)
              message.info(`已派发元数据任务 #${r.job_id}`)
            }} />
          </Tooltip>
          <Tooltip title={docInfo?.parsed ? '已解析，点击重新解析' : '解析 PDF（章节/分块/索引）'}>
            <Button icon={<FileTextOutlined />} onClick={async () => {
              const r = await api.parsePaper(detail.id)
              message.info(`已派发解析任务 #${r.job_id}，完成后可阅读与问答`)
            }} />
          </Tooltip>
          <Tooltip title="阅读 PDF（支持证据高亮）">
            <Button type="primary" ghost onClick={() => {
              if (!detail.has_file) { message.warning('该论文没有 PDF 文件'); return }
              onOpenReader(detail.id, null)
            }}>阅读</Button>
          </Tooltip>
          <Button size="small" onClick={async () => {
            try {
              const r = await api.reindexPaper(detail.id)
              message.info(`已派发重索引任务 #${r.job_id}`)
            } catch (e) { message.error(String(e)) }
          }}>重建索引</Button>
          <Popconfirm title="移入回收站？（可恢复）" onConfirm={async () => {
            await api.deletePaper(detail.id); message.success('已软删除'); onClose(); onChanged()
          }}>
            <Button danger size="small">删除</Button>
          </Popconfirm>
        </Space>
      }
    >
      <Descriptions size="small" column={2} bordered style={{ marginBottom: 16 }}>
        <Descriptions.Item label="DOI" span={2}>
          {detail.doi ? <Typography.Text copyable>{detail.doi}</Typography.Text> : <Typography.Text type="secondary">未识别</Typography.Text>}
          <ProvenanceTag prov={meta?.field_provenance?.title ? meta.field_provenance.title : undefined} />
        </Descriptions.Item>
        <Descriptions.Item label="arXiv">{detail.arxiv_id ?? '—'}</Descriptions.Item>
        <Descriptions.Item label="语言">{detail.language ?? '—'}</Descriptions.Item>
        <Descriptions.Item label="引用数">
          {meta?.citation_count ?? <Typography.Text type="secondary">未知</Typography.Text>}
        </Descriptions.Item>
        <Descriptions.Item label="当前文件">
          {currentVer && currentVer.paper_file_id != null
            ? <a href={`/api/v1/papers/${detail.id}/file`} target="_blank" rel="noreferrer">
                v{currentVer.version_no} · {currentVer.original_filename}（{Math.round((currentVer.size_bytes ?? 0) / 1024)} KB）
              </a>
            : <Typography.Text type="secondary">无文件（标识符导入）</Typography.Text>}
        </Descriptions.Item>
      </Descriptions>

      <div className="section-label">Topics · 主题</div>
      <Select mode="multiple" style={{ width: '100%', marginBottom: 16 }}
        placeholder="加入主题（工作流 2/3/4 的组织载体）"
        value={detail.topics.map((t) => t.id)}
        options={allTopics.map((t) => ({ value: t.id, label: t.name }))}
        onChange={(ids) => {
          const cur = new Set(detail.topics.map((t) => t.id))
          const next = new Set(ids)
          for (const id of cur) if (!next.has(id)) toggleTopic(id, false)
          for (const id of next) if (!cur.has(id)) toggleTopic(id, true)
        }} />

      <div className="section-label">Metadata · 元数据（人工修正即锁定）</div>
      {suggested.length > 0 && (
        <div style={{ background: '#fffbe6', border: '1px solid #ffe58f', borderRadius: 6, padding: 8, marginBottom: 12 }}>
          <Typography.Text type="warning">低置信外部命中（采纳才会写入）：</Typography.Text>
          {suggested.map(([field, sug]) => (
            <div key={field} style={{ marginTop: 4 }}>
              <Tag>{field}</Tag>
              <Typography.Text>{String(sug.value)}</Typography.Text>
              <Button size="small" type="link" onClick={() => actSuggestion(field, 'accept')}>采纳</Button>
              <Button size="small" type="link" danger onClick={() => actSuggestion(field, 'reject')}>拒绝</Button>
            </div>
          ))}
        </div>
      )}
      <Form form={form} layout="vertical">
        <Form.Item label={<span>标题 <ProvenanceTag prov={meta?.field_provenance?.title} />{locked.has('title') && <Tag color="gold">已锁定</Tag>}</span>}>
          <Input name="title" value={form.getFieldValue('title')} disabled={locked.has('title')}
            onChange={(e) => form.setFieldValue('title', e.target.value)} />
        </Form.Item>
        <Space size="large" style={{ display: 'flex' }}>
          <Form.Item label={<span>年份 <ProvenanceTag prov={meta?.field_provenance?.year} /></span>}>
            <InputNumber min={1000} max={2100} value={form.getFieldValue('year')}
              onChange={(v) => form.setFieldValue('year', v)} />
          </Form.Item>
          <Form.Item label={<span>期刊/会议 <ProvenanceTag prov={meta?.field_provenance?.venue} /></span>}>
            <Input style={{ width: 300 }} value={form.getFieldValue('venue')}
              onChange={(e) => form.setFieldValue('venue', e.target.value)} />
          </Form.Item>
        </Space>
        <Form.Item label={<span>摘要 <ProvenanceTag prov={meta?.field_provenance?.abstract} /></span>}>
          <Input.TextArea rows={3} value={form.getFieldValue('abstract')}
            onChange={(e) => form.setFieldValue('abstract', e.target.value)} />
        </Form.Item>
        <Button type="primary" onClick={saveManual} loading={saving}>保存人工修正</Button>
      </Form>

      <div className="section-label">Document Files · 文件版本</div>
      <Descriptions size="small" bordered column={1}>
        {detail.versions.map((v) => (
          <Descriptions.Item key={v.id} label={`v${v.version_no}${v.is_current ? '（当前）' : ''}`}>
            {v.original_filename} · {v.page_count ?? '?'} 页
            {v.has_text_layer === false && <Tag color="orange" style={{ marginLeft: 8 }}>无文本层</Tag>}
            <Typography.Text type="secondary" style={{ marginLeft: 8 }}>sha256: {v.sha256?.slice(0, 12)}…</Typography.Text>
          </Descriptions.Item>
        ))}
      </Descriptions>

      <div className="section-label">Reading &amp; Ask · 解析与问答</div>
      <div style={{ marginBottom: 10 }}>
        {docInfo?.parsed ? (
          <Tag color={docInfo.quality === 'high' ? 'green' : 'orange'}>
            {docInfo.pipeline} · {docInfo.quality} · {docInfo.chunk_count} 块
          </Tag>
        ) : (
          <Tag>未解析（点上方文件图标按钮解析）</Tag>
        )}
      </div>
      {detail.id && <AskPanel key={detail.id} paperId={detail.id} onJumpEvidence={jumpEvidence} />}
    </Drawer>
  )
}
