// 后端 API 封装与类型（P1）
export interface TopicBrief { id: number; name: string; color?: string | null }
export interface TagBrief { id: number; name: string }

export interface FileVersion {
  id: number; version_no: number; label?: string | null; is_current: boolean
  origin: string; paper_file_id?: number | null
  original_filename?: string | null; sha256?: string | null
  size_bytes?: number | null; page_count?: number | null; has_text_layer?: boolean | null
}

export interface ProvenanceEntry { source: string; confidence?: string | null; fetched_at?: string }

export interface PaperMetadataRow {
  title?: string | null
  authors?: { name: string }[] | null
  year?: number | null
  venue?: string | null
  venue_type?: string | null
  abstract?: string | null
  keywords?: string[] | null
  citation_count?: number | null
  language?: string | null
  field_provenance?: Record<string, ProvenanceEntry>
  locked_fields?: string[]
  suggested_fields?: Record<string, { value: unknown; from?: ProvenanceEntry }>
  citation_history?: { value: number; fetched_at: string; source: string }[]
}

export interface Paper {
  id: number; display_title: string; status: string; starred: boolean
  doi?: string | null; arxiv_id?: string | null; language?: string | null
  created_at: string; updated_at: string
  topics: TopicBrief[]; tags: TagBrief[]
  has_file: boolean; year?: number | null; venue?: string | null
}

export interface PaperDetail extends Paper {
  versions: FileVersion[]
  metadata_row: PaperMetadataRow | null
}

export interface ImportItemReport {
  filename: string; kind: string; paper_id?: number | null; message?: string | null
}
export interface ImportReport { items: ImportItemReport[]; imported: number; duplicates: number; failed: number }

export interface Job {
  id: number; job_type: string; entity_type?: string; entity_id?: number
  status: string; progress: number; stage?: string | null
  error?: { message?: string } | null; attempt: number
}

export interface Evidence {
  index: number; chunk_id: number; page_start: number; page_end: number
  breadcrumb: string; quote: string
}

const base = '/api/v1'

async function handle<T>(respOrPromise: Response | Promise<Response>): Promise<T> {
  const resp = await respOrPromise
  if (!resp.ok) {
    let detail = resp.statusText
    try {
      const body = await resp.json()
      detail = body.detail ?? JSON.stringify(body)
    } catch { /* ignore */ }
    throw new Error(detail)
  }
  return resp.json() as Promise<T>
}

export const api = {
  listPapers: (params: Record<string, unknown>) =>
    handle<{ total: number; items: Paper[] }>(fetch(`${base}/papers?${new URLSearchParams(
      Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== '').map(([k, v]) => [k, String(v)]),
    )}`)),
  getPaper: (id: number) => handle<PaperDetail>(fetch(`${base}/papers/${id}`)),
  patchPaper: (id: number, body: Partial<Pick<Paper, 'display_title' | 'status' | 'starred'>>) =>
    handle<Paper>(fetch(`${base}/papers/${id}`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    })),
  deletePaper: (id: number) => handle<{ ok: boolean }>(fetch(`${base}/papers/${id}`, { method: 'DELETE' })),
  restorePaper: (id: number) => handle<{ ok: boolean }>(fetch(`${base}/papers/${id}/restore`, { method: 'POST' })),
  paperFileUrl: (id: number, fileId?: number) => fileId
    ? `${base}/papers/${id}/files/${fileId}` : `${base}/papers/${id}/file`,

  importFiles: (files: File[], onDuplicate: string, paperId?: number) => {
    const fd = new FormData()
    files.forEach((f) => fd.append('files', f))
    fd.append('on_duplicate', onDuplicate)
    if (paperId) fd.append('paper_id', String(paperId))
    return handle<ImportReport>(fetch(`${base}/papers/import-files`, { method: 'POST', body: fd }))
  },
  importIdentifier: (identifier: string) =>
    handle<ImportItemReport>(fetch(`${base}/papers/import-identifier`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ identifier }),
    })),
  patchMetadata: (id: number, body: Record<string, unknown>) =>
    handle<PaperDetail>(fetch(`${base}/papers/${id}/metadata`, {
      method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
    })),
  refreshMetadata: (id: number) =>
    handle<{ job_id: number }>(fetch(`${base}/papers/${id}/metadata/refresh`, { method: 'POST' })),
  actSuggestion: (id: number, field: string, action: 'accept' | 'reject') =>
    handle<unknown>(fetch(`${base}/papers/${id}/metadata/suggested/${field}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ action }),
    })),

  listTopics: () => handle<TopicBrief[]>(fetch(`${base}/topics`)),
  createTopic: (name: string) =>
    handle<TopicBrief>(fetch(`${base}/topics`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name }),
    })),
  deleteTopic: (id: number) => handle<unknown>(fetch(`${base}/topics/${id}`, { method: 'DELETE' })),
  addPapersToTopic: (topicId: number, paperIds: number[]) =>
    handle<{ added: number }>(fetch(`${base}/topics/${topicId}/papers`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paper_ids: paperIds }),
    })),
  removePaperFromTopic: (topicId: number, paperId: number) =>
    handle<unknown>(fetch(`${base}/topics/${topicId}/papers/${paperId}`, { method: 'DELETE' })),

  listTags: () => handle<TagBrief[]>(fetch(`${base}/tags`)),
  tagPaper: (paperId: number, names: string[]) =>
    handle<{ tags: TagBrief[] }>(fetch(`${base}/papers/${paperId}/tags`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ names }),
    })),
  untagPaper: (paperId: number, tagId: number) =>
    handle<unknown>(fetch(`${base}/papers/${paperId}/tags/${tagId}`, { method: 'DELETE' })),

  listJobs: (params?: Record<string, string>) =>
    handle<Job[]>(fetch(`${base}/jobs?${new URLSearchParams(params ?? {})}`)),
  retryJob: (id: number) => handle<Job>(fetch(`${base}/jobs/${id}/retry`, { method: 'POST' })),

  // ---- P2 阅读/检索 ----
  parsePaper: (id: number) =>
    handle<{ job_id: number }>(fetch(`${base}/papers/${id}/parse`, { method: 'POST' })),
  getDocument: (id: number) => handle<{
    parsed: boolean; parsed_document_id?: number; pipeline?: string; quality?: string
    page_count?: number; chunk_count?: number; stats?: Record<string, unknown>
    sections?: { id: number; level: number; title: string; kind?: string | null
      page_start: number; page_end: number; inferred: boolean }[]
  }>(fetch(`${base}/papers/${id}/document`)),
  askPaper: (id: number, question: string) =>
    handle<{ answer: string; evidence: Evidence[]; parsed_document_id: number | null }>(
      fetch(`${base}/papers/${id}/ask`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ question }),
      })),
  // SSE 流式问答：先收 evidence 事件，再逐 token
  askPaperStream: (id: number, question: string, cb: {
    onEvidence: (ev: { evidence?: Evidence[]; candidate_evidence?: Evidence[]; citation_status?: string; parsed_document_id?: number | null; answer_override?: string }) => void
    onToken: (token: string) => void
    onError: (message: string) => void
  }, signal?: AbortSignal) => fetch(`${base}/papers/${id}/ask/stream`, {
    signal,
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  }).then(async (resp) => {
    if (!resp.ok || !resp.body) throw new Error(`HTTP ${resp.status}`)
    const reader = resp.body.getReader()
    const decoder = new TextDecoder()
    let buf = ''
    for (; ;) {
      const { done, value } = await reader.read()
      if (done) break
      buf += decoder.decode(value, { stream: true })
      const parts = buf.split('\n\n')
      buf = parts.pop() ?? ''
      for (const part of parts) {
        let event = 'message'
        const dataLines: string[] = []
        for (const line of part.split('\n')) {
          if (line.startsWith('event:')) event = line.slice(6).trim()
          else if (line.startsWith('data:')) dataLines.push(line.slice(5).trim())
        }
        if (dataLines.length === 0) continue
        const payload = JSON.parse(dataLines.join('\n'))
        if (event === 'evidence') cb.onEvidence(payload)
        else if (event === 'error') cb.onError(payload.message)
        else if (event === 'done') return
        else if (payload.token) cb.onToken(payload.token)
      }
    }
  }),
  locateChunk: (paperId: number, chunkId: number) => handle<{
    chunk_id: number; page_start: number; paper_file_id: number; breadcrumb: string; quote: string
    locations: { page: number; rects: [number, number, number, number][] }[]
  }>(fetch(`${base}/papers/${paperId}/chunks/${chunkId}/locate`)),
  search: (query: string, opts?: { paper_id?: number; topic_id?: number; top_k?: number }) =>
    handle<{ results: { chunk_id: number; paper_id: number; page_start: number
      page_end: number; breadcrumb: string; text: string; score: number }[] }>(
      fetch(`${base}/search`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ query, ...opts }),
      })),

  getReadingCard: (id: number) => handle<ReadingCard>(fetch(`${base}/papers/${id}/reading-card`)),
  saveReadingCard: (id: number, card: ReadingCard) => handle<ReadingCard>(fetch(`${base}/papers/${id}/reading-card`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ notes: card.notes, ai_drafts: card.ai_drafts,
      ai_evidence: Object.fromEntries(Object.entries(card.ai_evidence).map(([key, refs]) => [key,
        refs.map(r => ({ index: r.index, chunk_id: r.chunk_id }))])),
      evidence: Object.fromEntries(Object.entries(card.evidence).map(([key, refs]) => [key, refs.map(r => r.chunk_id)])),
      review_date: card.review_date, revision: card.revision }),
  })),
  readingCardExportUrl: (id: number) => `${base}/papers/${id}/reading-card.md`,
  compareCards: (ids: number[]) => handle<{ items: ComparisonCard[] }>(fetch(
    `${base}/reading-cards/compare?${ids.map(id => `paper_ids=${id}`).join('&')}`)),
  comparisonExportUrl: (ids: number[]) => `${base}/reading-cards/compare.md?${ids.map(id => `paper_ids=${id}`).join('&')}`,
  reindexPaper: (id: number) => handle<{ job_id: number }>(fetch(`${base}/papers/${id}/reindex`, { method: 'POST' })),
  citationPage: (id: number, page: number, fileId?: number, signal?: AbortSignal) =>
    handle<CitationPage>(fetch(`${base}/papers/${id}/citations?page=${page}${fileId ? `&file_id=${fileId}` : ''}`, { signal })),
  readerFile: (id: number, signal?: AbortSignal) => handle<{ paper_file_id: number; page_count: number }>(
    fetch(`${base}/papers/${id}/reader-file`, { signal })),
  analysisSettings: () => handle<AnalysisSettings>(fetch(`${base}/analysis/settings`)),
  saveAnalysisSettings: (body: AnalysisSettingsInput) => handle<AnalysisSettings>(fetch(`${base}/analysis/settings`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })),
  checkAnalysis: () => handle<{ ok: boolean; message: string }>(fetch(`${base}/analysis/check`, { method: 'POST' })),
  analysisPreview: (body: AnalysisRequest, signal?: AbortSignal) => handle<{ sources: AnalysisSource[]; characters: number }>(
    fetch(`${base}/analysis/preview`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal })),
  analysisHistory: (id: number) => handle<AnalysisResult[]>(fetch(`${base}/papers/${id}/analysis-runs`)),
  cancelAnalysis: (id: number) => fetch(`${base}/analysis/runs/${id}/cancel`, { method: 'POST' }),
  analysisExportUrl: (id: number) => `${base}/analysis/runs/${id}.md`,
  analyze: async (body: AnalysisRequest, cb: {
    onStart: (run: AnalysisResult & { cached?: boolean }) => void
    onToken: (token: string) => void
    onDone: (run: AnalysisResult) => void
  }, signal?: AbortSignal) => {
    const response = await fetch(`${base}/analysis/run`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal })
    if (!response.ok) { await handle(response); return }
    if (!response.body) throw new Error('接口没有返回可读内容')
    const reader = response.body.getReader(), decoder = new TextDecoder()
    let buffer = '', completed = false
    try {
      while (true) {
        const { value, done } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })
        const events = buffer.split('\n\n'); buffer = events.pop() ?? ''
        for (const block of events) {
          const kind = block.split('\n').find(line => line.startsWith('event:'))?.slice(6).trim()
          const data = JSON.parse(block.split('\n').filter(line => line.startsWith('data:')).map(line => line.slice(5).trim()).join('\n'))
          if (kind === 'start') cb.onStart(data)
          else if (kind === 'token') cb.onToken(data.token)
          else if (kind === 'done') { completed = true; cb.onDone(data) }
          else if (kind === 'error') throw new Error(data.message)
        }
      }
      if (!completed) throw new Error('分析连接提前结束，请重试；部分内容不作为已完成结论')
    } finally { await reader.cancel().catch(() => {}); reader.releaseLock() }
  },
  annotations: (id: number) => handle<ResearchAnnotation[]>(fetch(`${base}/papers/${id}/annotations`)),
  addAnnotation: (id: number, body: { selection?: TextSelection; chunk_id?: number; note?: string }) =>
    handle<ResearchAnnotation>(fetch(`${base}/papers/${id}/annotations`, { method: 'POST',
      headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })),
  editAnnotation: (id: number, note: string, revision: number) => handle<ResearchAnnotation>(fetch(`${base}/annotations/${id}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ note, revision }),
  })),
  deleteAnnotation: (id: number) => handle<{ ok: boolean }>(fetch(`${base}/annotations/${id}`, { method: 'DELETE' })),
  notesExportUrl: (id: number) => `${base}/papers/${id}/annotations.md`,
  findInFile: (id: number, fileId: number, query: string, signal?: AbortSignal) =>
    handle<{ locations: { page: number; rects: PdfRect[] }[] }>(fetch(`${base}/papers/${id}/find-text`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file_id: fileId, query }), signal,
    })),
  resolveCitation: (id: number, body: CitationRequest, signal?: AbortSignal) =>
    handle<CitationResolution>(fetch(`${base}/papers/${id}/citations/resolve`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
    })),
  relatedCitation: (id: number, body: CitationRequest & { target_paper_id: number; target_file_id: number }, signal?: AbortSignal) =>
    handle<RelatedPassages>(fetch(`${base}/papers/${id}/citations/related`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body), signal,
    })),

  // ---- 模型选择 ----
  listModels: () => handle<{
    ollama_online: boolean; chat_models: string[]; active_chat_model: string
    profile_chat_model: string; profile_chat_kind: string; embedding_model: string
  }>(fetch(`${base}/models`)),
  setActiveModel: (kind: 'chat', model: string) =>
    handle<{ active_chat_model: string }>(fetch(`${base}/models/active`, {
      method: 'PUT', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ kind, model }),
    })),
}

export const CARD_FIELDS = {
  problem: '解决的问题', method: '核心方法', objective: '学习目标与损失',
  shapes: '张量形状与公式', experiment: '关键实验证据', limitations: '局限',
  questions: '待查问题', retelling: '我的复述',
} as const
export type CardField = keyof typeof CARD_FIELDS
export interface CardEvidence {
  chunk_id: number; parsed_document_id?: number; paper_file_id?: number
  page_start: number; page_end: number; breadcrumb: string; quote: string
}
export interface ReadingCard {
  paper_id: number; notes: Partial<Record<CardField, string>>
  ai_drafts: Partial<Record<CardField, string>>
  ai_evidence: Partial<Record<CardField, (CardEvidence & { index: number })[]>>
  evidence: Partial<Record<CardField, CardEvidence[]>>
  review_date: string | null; revision: number; updated_at?: string | null
}
export interface ComparisonCard extends ReadingCard { title: string; url: string }

export type PdfRect = [number, number, number, number]
export interface CitationMarker {
  id: string; page: number; label: string; numbers: number[]; rects: PdfRect[]; context: string
  style?: 'author-year'; reference_labels?: Record<number, string>; ambiguous?: boolean
}
export interface BibliographyEntry {
  number: number; text: string; page: number; rects: PdfRect[]; doi: string | null; arxiv_id: string | null
}
export interface CitationPage {
  paper_file_id: number; page_count: number; markers: CitationMarker[]
  references: BibliographyEntry[]; warnings: string[]
}
export interface CitationRequest { file_id: number; marker_id: string; number: number }
export interface CitationMatch {
  paper_id: number; paper_file_id: number | null; title: string; basis: 'doi' | 'arxiv' | 'title'; url: string | null
}
export interface CitationResolution {
  source_paper_id: number; source_file_id: number; marker: CitationMarker; number: number
  reference: BibliographyEntry | null; status: 'matched' | 'confirm' | 'missing' | 'unresolved'
  message: string; matches: CitationMatch[]
}
export interface RelatedPassages {
  status: 'candidates' | 'not_found' | 'not_parsed' | 'unavailable' | 'version_changed'; message: string
  parsed_document_id?: number
  candidates: { chunk_id: number; paper_id: number; page_start: number; page_end: number
    text: string; breadcrumb: string; score: number; dist: number | null }[]
}
export interface TextSelection { paper_id: number; file_id: number; page: number; text: string }
export type SelectionAction = 'explain' | 'question' | 'note'
export type AnalysisMode = 'explain' | 'review' | 'compare' | 'question'
export interface AnalysisSettingsInput {
  enabled: boolean; provider: 'deepseek' | 'opencode' | 'opencode-go' | 'custom'
  base_url: string; model: string; protocol: 'chat' | 'responses'; timeout: number
  stream: boolean; use_proxy: boolean; api_key?: string; clear_key?: boolean
}
export interface AnalysisSettings extends AnalysisSettingsInput {
  has_api_key: boolean; revision: number; usage_note: string
  presets: Record<AnalysisSettingsInput['provider'], { base_url: string; model: string; key_env: string }>
}
export interface AnalysisRequest { mode: AnalysisMode; paper_ids: number[]; question: string
  selection?: TextSelection; force?: boolean; document_files?: Record<number, number> }
export interface AnalysisSource {
  index: number; paper_id: number; paper_title: string; paper_file_id: number; file_sha256: string
  page: number; quote: string; rects: PdfRect[]; chunk_id?: number; parsed_document_id?: number
}
export interface AnalysisResult {
  id: number; mode: AnalysisMode; paper_ids: number[]; question: string; status: string
  provider: string; model: string; answer: string; sources: AnalysisSource[]; error?: string; cached?: boolean
}
export interface ResearchAnnotation { id: number; owner_paper_id: number; source_paper_id: number
  paper_file_id: number; page: number; quote: string; rects: PdfRect[]; note: string; revision: number }
