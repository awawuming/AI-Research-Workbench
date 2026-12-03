// AI Research Workbench P1 主界面：文献库 + 导入 + 主题 + 任务进度
import {
  Alert, App as AntApp, Badge, Button, Drawer, Empty, Input, Modal, Popconfirm,
  Progress, Select, Space, Table, Tag, Tooltip, Typography, Upload,
} from 'antd'
import {
  CloudUploadOutlined, DownloadOutlined, ExportOutlined, LinkOutlined, SearchOutlined,
  StarFilled, StarOutlined,
} from '@ant-design/icons'
import type { ColumnsType } from 'antd/es/table'
import { lazy, Suspense, useCallback, useEffect, useMemo, useState } from 'react'
import { api, type ImportReport, type Job, type Paper } from './api'
import PaperDrawer from './PaperDrawer'
import ComparisonPanel from './ComparisonPanel'
import ModelSettings from './ModelSettings'

const PdfReader = lazy(() => import('./PdfReader'))
import type { Highlight } from './PdfReader'

const STATUS_LABEL: Record<string, { label: string; color: string }> = {
  unread: { label: '未读', color: 'default' },
  skimming: { label: '略读', color: 'processing' },
  deep_read: { label: '精读', color: 'success' },
  archived: { label: '归档', color: 'default' },
}

function ImportPanel({ onDone }: { onDone: () => void }) {
  const { message } = AntApp.useApp()
  const [report, setReport] = useState<ImportReport | null>(null)
  const [busy, setBusy] = useState(false)
  const [identifier, setIdentifier] = useState('')

  const uploadFiles = async (files: File[]) => {
    if (files.length === 0) return
    setBusy(true)
    try {
      const r = await api.importFiles(files, 'skip')
      setReport(r)
      onDone()
      if (r.failed > 0) message.warning(`${r.failed} 个文件导入失败，原因见下方报告`)
      else message.success(`导入 ${r.imported} 篇，重复拦截 ${r.duplicates} 篇`)
    } catch (e) { message.error(String(e)) } finally { setBusy(false) }
  }

  const importId = async () => {
    if (!identifier.trim()) return
    setBusy(true)
    try {
      const r = await api.importIdentifier(identifier.trim())
      setReport({
        items: [r],
        imported: r.kind === 'imported' ? 1 : 0,
        duplicates: r.kind === 'duplicate_file' ? 1 : 0,
        failed: r.kind === 'failed' ? 1 : 0,
      })
      setIdentifier('')
      onDone()
    } catch (e) { message.error(String(e)) } finally { setBusy(false) }
  }

  return (
    <div>
      <Upload.Dragger multiple directory accept=".pdf" showUploadList={false}
        customRequest={({ file }) => uploadFiles([file as File])} disabled={busy}>
        <p className="ant-upload-drag-icon"><CloudUploadOutlined /></p>
        <p className="ant-upload-text">拖入 PDF / 点击选择（支持整个文件夹）</p>
        <p className="ant-upload-hint">按文件内容去重；导入后自动整理文献信息</p>
      </Upload.Dragger>
      <Space.Compact style={{ width: '100%', marginTop: 12 }}>
        <Input placeholder="粘贴 DOI / arXiv ID / 链接（如 10.1000/xxx 或 arxiv.org/abs/1706.03762）"
          value={identifier} onChange={(e) => setIdentifier(e.target.value)}
          onPressEnter={importId} />
        <Button type="primary" icon={<LinkOutlined />} onClick={importId} loading={busy}>标识符导入</Button>
      </Space.Compact>
      {report && (
        <Alert style={{ marginTop: 12 }} type={report.failed > 0 ? 'warning' : 'success'}
          title={`导入 ${report.imported} · 重复 ${report.duplicates} · 失败 ${report.failed}`}
          description={report.items.map((it, i) => (
            <div key={i} style={{ fontSize: 12 }}>
              <Tag color={it.kind === 'imported' ? 'green' : it.kind === 'failed' ? 'red' : 'orange'}>
                {it.kind}
              </Tag>
              {it.filename} {it.message ? `— ${it.message}` : ''}
            </div>
          ))} closable={{ onClose: () => setReport(null) }} />
      )}
    </div>
  )
}

function JobBadge({ trigger }: { trigger: number }) {
  const [open, setOpen] = useState(false)
  const [jobs, setJobs] = useState<Job[]>([])

  useEffect(() => {
    let stop = false
    const tick = async () => {
      try {
        const list = await api.listJobs({ limit: '30' })
        if (!stop) setJobs(list)
      } catch { /* backend down */ }
    }
    const timer = setInterval(() => { if (!document.hidden) tick() }, 4000)
    tick()
    return () => { stop = true; clearInterval(timer) }
  }, [trigger])

  const activeCount = jobs.filter((j) => j.status === 'queued' || j.status === 'running').length
  return (
    <>
      <Badge count={activeCount} offset={[-4, 4]}>
        <Button onClick={() => setOpen(true)}>任务</Button>
      </Badge>
      <Drawer title="后台任务" open={open} onClose={() => setOpen(false)} size="min(480px, 100vw)">
        {jobs.length === 0 && <Typography.Text type="secondary">暂无任务</Typography.Text>}
        {jobs.map((j) => (
          <div key={j.id} className="job-row">
            <Space>
              <Tag>{j.job_type}</Tag>
              <Typography.Text type="secondary">#{j.id} → paper {j.entity_id}</Typography.Text>
              <Tag color={j.status === 'succeeded' ? 'green' : j.status === 'failed' ? 'red' : 'blue'}>
                {j.status}
              </Tag>
              {j.status === 'failed' && (
                <Popconfirm title="重试该任务？" onConfirm={async () => { await api.retryJob(j.id) }}>
                  <Button size="small" type="link">重试</Button>
                </Popconfirm>
              )}
            </Space>
            <Progress percent={Math.round(j.progress)} size="small"
              status={j.status === 'failed' ? 'exception' : j.status === 'succeeded' ? 'success' : 'active'} />
            {j.stage && <Typography.Text type="secondary" style={{ fontSize: 12 }}>{j.stage}</Typography.Text>}
            {j.error?.message && (
              <Typography.Paragraph type="danger" style={{ fontSize: 12, marginBottom: 0 }}>
                {j.error.message}
              </Typography.Paragraph>
            )}
          </div>
        ))}
      </Drawer>
    </>
  )
}

function TopicsModal({ open, onClose, onChanged }: { open: boolean; onClose: () => void; onChanged: () => void }) {
  const { message } = AntApp.useApp()
  const [topics, setTopics] = useState<{ id: number; name: string }[]>([])
  const [name, setName] = useState('')

  const load = useCallback(() => {
    api.listTopics().then(setTopics).catch((e) => message.error(String(e)))
  }, [message])
  useEffect(() => { if (open) load() }, [open, load])

  const create = async () => {
    if (!name.trim()) return
    try {
      await api.createTopic(name.trim()); setName(''); load(); onChanged()
    } catch (e) { message.error(String(e)) }
  }

  return (
    <Modal title="研究主题" open={open} footer={null} onCancel={onClose}>
      <Space.Compact style={{ width: '100%', marginBottom: 12 }}>
        <Input placeholder="新主题名称（如：实时换脸）" value={name}
          onChange={(e) => setName(e.target.value)} onPressEnter={create} />
        <Button type="primary" onClick={create}>创建</Button>
      </Space.Compact>
      {topics.map((t) => (
        <div key={t.id} style={{ display: 'flex', justifyContent: 'space-between', padding: '6px 0', borderBottom: '1px solid #f0f0f0' }}>
          <span>{t.name}</span>
          <Popconfirm title="删除主题？（论文本体不受影响）" onConfirm={async () => {
            await api.deleteTopic(t.id); load(); onChanged()
          }}>
            <Button size="small" type="text" danger>删除</Button>
          </Popconfirm>
        </div>
      ))}
    </Modal>
  )
}

function SearchModal({ open, onClose, onOpenPaper }: {
  open: boolean; onClose: () => void; onOpenPaper: (paperId: number) => void
}) {
  const [results, setResults] = useState<{ chunk_id: number; paper_id: number
    page_start: number; breadcrumb: string; text: string; score: number }[]>([])
  const [q, setQ] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const doSearch = async () => {
    if (!q.trim()) return
    setBusy(true)
    setError(null)
    try { setResults((await api.search(q.trim(), { top_k: 12 })).results) }
    catch (e) { setError(String(e)) }
    finally { setBusy(false) }
  }

  return (
    <Modal title="全库混合检索（向量 + 关键词）" open={open} onCancel={onClose} footer={null}
      width="min(720px, calc(100vw - 32px))">
      <Space.Compact style={{ width: '100%', marginBottom: 12 }}>
        <Input placeholder="跨论文搜索（如：attention 机制、中文 文献 分析）"
          value={q} onChange={(e) => setQ(e.target.value)} onPressEnter={doSearch} />
        <Button type="primary" icon={<SearchOutlined />} onClick={doSearch} loading={busy}>检索</Button>
      </Space.Compact>
      {error && (
        <Alert className="library-alert" type="error" showIcon
          title="检索失败" description={error.replace(/^Error:\s*/, '')} />
      )}
      {results.map((r) => (
        <div key={r.chunk_id} style={{ borderBottom: '1px solid #f0f0f0', padding: '8px 0', cursor: 'pointer' }}
          onClick={() => { onOpenPaper(r.paper_id); onClose() }}>
          <Tag color="blue">页 {r.page_start}</Tag>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>{r.breadcrumb}</Typography.Text>
          <div style={{ fontSize: 13, marginTop: 2 }}>{r.text.slice(0, 160)}…</div>
        </div>
      ))}
      {results.length === 0 && !busy && (
        <Empty className="empty-state" image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="输入检索词，搜索结果可点击跳转到论文详情。" />
      )}
    </Modal>
  )
}

function AppInner() {
  const { message } = AntApp.useApp()
  const [papers, setPapers] = useState<Paper[]>([])
  const [total, setTotal] = useState(0)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [reloadKey, setReloadKey] = useState(0)
  const [page, setPage] = useState(1)
  const [q, setQ] = useState('')
  const [topicId, setTopicId] = useState<number | null>(null)
  const [status, setStatus] = useState<string | null>(null)
  const [topics, setTopics] = useState<{ id: number; name: string }[]>([])
  const [detailId, setDetailId] = useState<number | null>(null)
  const [importOpen, setImportOpen] = useState(false)
  const [topicsOpen, setTopicsOpen] = useState(false)
  const [searchOpen, setSearchOpen] = useState(false)
  const [compareOpen, setCompareOpen] = useState(false)
  const [modelSettingsOpen, setModelSettingsOpen] = useState(false)
  const [reader, setReader] = useState<{ paperId: number; highlight: Highlight | null } | null>(null)
  const [jobTrigger, setJobTrigger] = useState(0)
  const [modelsInfo, setModelsInfo] = useState<{
    ollama_online: boolean; chat_models: string[]; active_chat_model: string
    embedding_model: string
  } | null>(null)

  const loadModels = useCallback(() => {
    api.listModels().then(setModelsInfo).catch(() => setModelsInfo(null))
  }, [])
  useEffect(() => { loadModels() }, [loadModels]) // eslint-disable-line react-hooks/exhaustive-deps

  const load = useCallback(async () => {
    try {
      const r = await api.listPapers({ q, topic_id: topicId, status, page, page_size: 50 })
      setPapers(r.items); setTotal(r.total); setLoadError(null)
    } catch (e) {
      setLoadError(String(e))
    }
  }, [q, topicId, status, page])

  useEffect(() => {
    let active = true
    api.listPapers({ q, topic_id: topicId, status, page, page_size: 50 })
      .then((r) => {
        if (active) { setPapers(r.items); setTotal(r.total); setLoadError(null) }
      })
      .catch((e) => {
        if (active) { setPapers([]); setTotal(0); setLoadError(String(e)) }
      })
      .finally(() => { if (active) setLoading(false) })
    return () => { active = false }
  }, [q, topicId, status, page, reloadKey])
  useEffect(() => {
    api.listTopics().then(setTopics).catch((e) => message.error(String(e)))
  }, [topicsOpen, message])

  const columns: ColumnsType<Paper> = useMemo(() => [
    {
      title: '', key: 'star', width: 44,
      render: (_, p) => (
        <Button type="text" size="small"
          aria-label={p.starred ? '取消星标' : '设为星标'}
          icon={p.starred ? <StarFilled style={{ color: 'var(--star)' }} /> : <StarOutlined />}
          onClick={async (e) => { e.stopPropagation(); await api.patchPaper(p.id, { starred: !p.starred }); load() }} />
      ),
    },
    {
      title: '标题', dataIndex: 'display_title', key: 'title', ellipsis: true,
      render: (t: string, p) => (
        <button type="button" className="paper-title" title={t}
          onClick={(e) => { e.stopPropagation(); setDetailId(p.id) }}>{t}</button>
      ),
    },
    { title: '年份', dataIndex: 'year', key: 'year', width: 72, align: 'right', className: 'num' },
    { title: '来源', dataIndex: 'venue', key: 'venue', ellipsis: true, width: 180, responsive: ['sm'] },
    {
      title: '状态', dataIndex: 'status', key: 'status', width: 92,
      render: (s: string) => <Tag color={STATUS_LABEL[s]?.color}>{STATUS_LABEL[s]?.label ?? s}</Tag>,
    },
    {
      title: '主题', key: 'topics', width: 160, responsive: ['md'],
      render: (_, p) => p.topics.map((t) => <Tag key={t.id} color="blue">{t.name}</Tag>),
    },
    { title: '标签', key: 'tags', width: 140, responsive: ['lg'], render: (_, p) => p.tags.map((t) => <Tag key={t.id}>{t.name}</Tag>) },
    {
      title: '标识符', key: 'ids', width: 150, responsive: ['lg'],
      render: (_, p) => (
        <Space size={4}>
          {p.doi && <Tooltip title={p.doi}><Tag>DOI</Tag></Tooltip>}
          {p.arxiv_id && <Tooltip title={`arXiv:${p.arxiv_id}`}><Tag>arXiv</Tag></Tooltip>}
          {!p.has_file && <Tag color="orange">无文件</Tag>}
        </Space>
      ),
    },
  ], [load])

  return (
    <>
      <header className="masthead">
        <div className="masthead-inner">
          <div>
            <div className="masthead-brand">
              AI Research <span className="accent">Workbench</span>
            </div>
            <div className="masthead-sub">Research Library · Paper Analysis · Evidence First</div>
          </div>
          <div className="masthead-actions">
            <Tooltip title={modelsInfo?.ollama_online
              ? `可选本地问答；embedding 检索模型为 ${modelsInfo.embedding_model}`
              : 'Ollama 未在线——启动 Ollama 后刷新可选模型'}>
              <Select size="small" style={{ width: 180 }} value={modelsInfo?.active_chat_model}
                aria-label="本地问答模型"
                placeholder="本地问答（可选）" loading={!modelsInfo}
                status={modelsInfo && !modelsInfo.ollama_online ? 'warning' : undefined}
                options={(modelsInfo?.chat_models ?? []).map((m) => ({ value: m, label: m }))}
                onChange={async (m) => {
                  try {
                    await api.setActiveModel('chat', m)
                    message.success(`问答模型已切换为 ${m}（立即生效，跨重启保留）`)
                    loadModels()
                  } catch (e) { message.error(String(e)) }
                }} />
            </Tooltip>
            <JobBadge trigger={jobTrigger} />
            <Button onClick={() => setModelSettingsOpen(true)}>分析 API 设置</Button>
            <Button type="primary" icon={<CloudUploadOutlined />} onClick={() => setImportOpen(true)}>导入论文</Button>
          </div>
        </div>
      </header>

      <div className="page-body">
        <div className="library-toolbar">
          <div className="toolbar-group toolbar-group--filters">
            <Input.Search className="library-search" placeholder="筛选标题 / DOI / arXiv" allowClear
              aria-label="筛选文献"
              onSearch={(v) => { setLoading(true); setQ(v); setPage(1) }} />
            <Select placeholder="主题" allowClear style={{ width: 150 }} value={topicId}
              aria-label="按主题筛选"
              options={topics.map((t) => ({ value: t.id, label: t.name }))}
              onChange={(v) => { setLoading(true); setTopicId(v ?? null); setPage(1) }} />
            <Select placeholder="状态" allowClear style={{ width: 110 }} value={status}
              aria-label="按阅读状态筛选"
              options={Object.entries(STATUS_LABEL).map(([v, o]) => ({ value: v, label: o.label }))}
              onChange={(v) => { setLoading(true); setStatus(v ?? null); setPage(1) }} />
          </div>
          <div className="toolbar-group toolbar-group--actions">
            <Button size="small" icon={<SearchOutlined />} onClick={() => setSearchOpen(true)}>语义检索</Button>
            <Button size="small" onClick={() => setCompareOpen(true)}>阅读对比</Button>
            <Button size="small" icon={<ExportOutlined />} onClick={() => setTopicsOpen(true)}>管理主题</Button>
            <span className="library-divider" aria-hidden="true" />
            <Button size="small" icon={<DownloadOutlined />} href="/api/v1/export/papers.csv" target="_blank">CSV</Button>
            <Button size="small" icon={<DownloadOutlined />} href="/api/v1/export/papers.json" target="_blank">JSON</Button>
          </div>
        </div>

        {loadError && (
          <Alert className="library-alert" type="error" showIcon
            closable={{ onClose: () => setLoadError(null) }}
            title="无法加载文献库"
            description={<span>请确认后端服务和数据库已启动，然后重试。<code className="error-detail">{loadError.replace(/^Error:\s*/, '')}</code></span>}
            action={<Button size="small" onClick={() => { setLoading(true); setReloadKey((k) => k + 1) }}>重试</Button>} />
        )}

        <Table<Paper> rowKey="id" className="paper-table" columns={columns} dataSource={papers}
          size="middle" loading={loading}
          locale={{
            emptyText: (
              <Empty className="empty-state" image={Empty.PRESENTED_IMAGE_SIMPLE}
                description="还没有文献。导入 PDF，或粘贴 DOI / arXiv ID 开始。">
                <Button type="primary" onClick={() => setImportOpen(true)}>导入论文</Button>
              </Empty>
            ),
          }}
          pagination={{ current: page, pageSize: 50, total, onChange: (p) => { setLoading(true); setPage(p) }, showTotal: (t) => `共 ${t} 篇` }}
          onRow={(p) => ({ onClick: () => setDetailId(p.id), style: { cursor: 'pointer' } })} />

        <Drawer title="导入论文" open={importOpen} onClose={() => setImportOpen(false)} size="min(520px, 100vw)">
          <ImportPanel onDone={() => { load(); setJobTrigger((x) => x + 1) }} />
        </Drawer>
        <TopicsModal open={topicsOpen} onClose={() => setTopicsOpen(false)}
          onChanged={() => { load(); api.listTopics().then(setTopics).catch((e) => message.error(String(e))) }} />
        <SearchModal open={searchOpen} onClose={() => setSearchOpen(false)}
          onOpenPaper={(pid) => setDetailId(pid)} />
        <ComparisonPanel open={compareOpen} onClose={() => setCompareOpen(false)} papers={papers} />
        <ModelSettings open={modelSettingsOpen} onClose={() => setModelSettingsOpen(false)} />
        <PaperDrawer paperId={detailId} onClose={() => setDetailId(null)}
          onChanged={() => { load(); setJobTrigger((x) => x + 1) }}
          onOpenReader={(pid, hl) => setReader({ paperId: pid, highlight: hl })} />
        {/* 阅读器必须挂顶层：antd v6 的 Modal 在 Drawer 子树内嵌套时 portal 内容会丢失 */}
        <Suspense fallback={null}>
          {reader && (
            <PdfReader key={`${reader.paperId}:${reader.highlight?.page ?? 'none'}`}
              paperId={reader.paperId} open
              onClose={() => setReader(null)} highlight={reader.highlight} onOpenSettings={() => setModelSettingsOpen(true)} />
          )}
        </Suspense>
      </div>
    </>
  )
}

// antd 的 App 组件既是 context provider 又是 DOM 容器：useApp() 必须在 <AntApp> 的子树内调用，
// 否则拿到的是 context 默认值 {message:{}}，message.error 为 undefined，后端一报错前端就崩在错误处理上。
export default function App() {
  return (
    <AntApp>
      <AppInner />
    </AntApp>
  )
}
