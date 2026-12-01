import { forwardRef, useEffect, useImperativeHandle } from 'react'
import { App } from 'antd'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import PdfReader from './PdfReader'
import { api, type CitationResolution } from './api'

const spies = vi.hoisted(() => ({ sourceMounts: 0, restore: vi.fn(), locate: vi.fn() }))
vi.mock('./DocumentPane', () => ({ default: forwardRef(({ title, onCitation }: {
  title: string; onCitation?: (marker: unknown) => void
}, ref) => {
  useEffect(() => { if (title === '主论文') spies.sourceMounts++ }, [title])
  useImperativeHandle(ref, () => ({ snapshot: () => ({ page: 3, zoom: 1.25, scrollTop: 321, scrollLeft: 12 }),
    restore: spies.restore, locate: spies.locate }))
  return <section aria-label={title}><p>{title}</p>{onCitation && [1, 2].map(number =>
    <button key={number} onClick={() => onCitation({ id: `marker-${number}`, page: 3,
      label: `[${number}]`, numbers: [number], rects: [[.1, .2, .3, .4]], context: 'Source paragraph with a citation.' })}>
      正文引用{number}
    </button>)}</section>
}) }))
vi.mock('./ReadingCardPanel', () => ({ default: () => <input aria-label="个人笔记" /> }))
vi.mock('./AnalysisPanel', () => ({ default: () => <div>分析面板</div> }))
vi.mock('./ModelSettings', () => ({ default: () => null }))
vi.mock('./AnnotationsPanel', () => ({ default: () => <div>证据夹</div> }))
vi.mock('./api', async original => ({ ...await original<typeof import('./api')>(), api: {
  resolveCitation: vi.fn(), relatedCitation: vi.fn(), locateChunk: vi.fn(), citationPage: vi.fn(),
  listPapers: vi.fn().mockResolvedValue({ items: [] }),
} }))

function resolved(number = 1, status: 'matched' | 'confirm' = 'matched'): CitationResolution {
  return { source_paper_id: 1, source_file_id: 11, marker: { id: `marker-${number}`, page: 3,
    label: `[${number}]`, numbers: [number], rects: [], context: 'source' }, number,
    reference: { number, text: 'A. Author. Reference paper.', page: 8, rects: [], doi: null, arxiv_id: null },
    status, message: status === 'matched' ? '标识符一致' : '请确认标题匹配',
    matches: [{ paper_id: number + 1, paper_file_id: number + 21, title: `Reference ${number}`,
      basis: status === 'matched' ? 'doi' : 'title', url: null }] }
}
function mount() {
  return render(<App><PdfReader paperId={1} open onClose={vi.fn()}
    highlight={{ fileId: 11, page: 3, rects: [] }} /></App>)
}
beforeEach(() => {
  vi.clearAllMocks(); spies.sourceMounts = 0
  vi.mocked(api.resolveCitation).mockImplementation(async (_, body) => resolved(body.number))
  vi.mocked(api.relatedCitation).mockResolvedValue({ status: 'not_found', candidates: [], message: '未定位到可靠段落' })
})

describe('citation reading workflow', () => {
  it('opens a reference alongside the mounted source and restores the original viewport', async () => {
    const user = userEvent.setup(); mount()
    await user.click(screen.getByRole('tab', { name: '阅读卡片' }))
    await user.type(screen.getByRole('textbox', { name: '个人笔记' }), 'Keep my draft')
    await user.click(screen.getByText('正文引用1'))
    await screen.findByRole('region', { name: 'Reference 1' })
    expect(spies.sourceMounts).toBe(1)
    expect(screen.getByRole('region', { name: '主论文' })).toBeTruthy()
    await user.click(screen.getByText('返回原引用位置'))
    expect(spies.restore).toHaveBeenCalledWith({ page: 3, zoom: 1.25, scrollTop: 321, scrollLeft: 12 })
    await user.click(screen.getByRole('tab', { name: '阅读卡片' }))
    expect((screen.getByRole('textbox', { name: '个人笔记' }) as HTMLInputElement).value).toBe('Keep my draft')
  })

  it('requires confirmation before searching title-only matches', async () => {
    vi.mocked(api.resolveCitation).mockResolvedValue(resolved(1, 'confirm'))
    const user = userEvent.setup(); mount()
    await user.click(screen.getByText('正文引用1'))
    await screen.findByText('请确认标题匹配')
    expect(api.relatedCitation).not.toHaveBeenCalled()
    await user.click(screen.getByRole('button', { name: /标题候选/ }))
    await waitFor(() => expect(api.relatedCitation).toHaveBeenCalledTimes(1))
    expect(vi.mocked(api.relatedCitation).mock.calls[0][1]).toMatchObject({ target_paper_id: 2, target_file_id: 22 })
  })

  it('ignores a stale resolution after another citation is clicked', async () => {
    let finish: (value: CitationResolution) => void = () => {}
    vi.mocked(api.resolveCitation).mockImplementation(async (_, body) => body.number === 1
      ? await new Promise<CitationResolution>(resolve => { finish = resolve }) : resolved(2))
    const user = userEvent.setup(); mount()
    await user.click(screen.getByText('正文引用1'))
    await user.click(screen.getByText('正文引用2'))
    await screen.findByRole('region', { name: 'Reference 2' })
    finish(resolved(1))
    await waitFor(() => expect(screen.queryByRole('region', { name: 'Reference 1' })).toBeNull())
    expect(spies.sourceMounts).toBe(1)
  })
})
