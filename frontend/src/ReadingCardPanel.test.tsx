import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { App } from 'antd'
import ReadingCardPanel from './ReadingCardPanel'
import { api, type ReadingCard } from './api'

vi.mock('./api', async original => ({ ...await original<typeof import('./api')>(),
  api: { getReadingCard: vi.fn(), saveReadingCard: vi.fn(), readingCardExportUrl: () => '/export.md' },
}))
vi.mock('./AskPanel', () => ({ default: ({ onVerifiedAnswer }: {
  onVerifiedAnswer: (value: unknown) => void
}) => <button onClick={() => onVerifiedAnswer({ answer: 'AI interpretation [2]', evidence: [{
  index: 2, chunk_id: 7, page_start: 3, page_end: 3, breadcrumb: 'Method', quote: 'source text',
}] })}>模拟已校验引用的回答</button> }))

const freshCard = (): ReadingCard => ({ paper_id: 1, notes: {}, ai_drafts: {}, ai_evidence: {},
  evidence: {}, revision: 0, review_date: null })

beforeEach(() => {
  vi.clearAllMocks()
  vi.mocked(api.getReadingCard).mockResolvedValue(freshCard())
})

function mount() {
  return render(<App><ReadingCardPanel paperId={1} onJumpEvidence={vi.fn()} onDirtyChange={vi.fn()} /></App>)
}

describe('reading cards preserve user work', () => {
  it('stores AI text and numbered sources separately without replacing personal notes', async () => {
    const user = userEvent.setup()
    vi.mocked(api.saveReadingCard).mockImplementation(async (_, card) => ({ ...card, revision: 1 }))
    mount()
    const note = await screen.findByPlaceholderText('用自己的话解释方法、证据和疑问')
    await user.type(note, 'My explanation')
    await user.click(screen.getByText('本地问答（可选）'))
    await user.click(screen.getByText('模拟已校验引用的回答'))
    await user.click(screen.getByText('将本次有效引用回答存为本栏草稿'))
    expect((note as HTMLTextAreaElement).value).toBe('My explanation')
    await user.click(screen.getByRole('button', { name: '保存卡片' }))
    await waitFor(() => expect(api.saveReadingCard).toHaveBeenCalledTimes(1))
    const saved = vi.mocked(api.saveReadingCard).mock.calls[0][1]
    expect(saved.notes.problem).toBe('My explanation')
    expect(saved.ai_drafts.problem).toBe('AI interpretation [2]')
    expect(saved.ai_evidence.problem?.[0]).toMatchObject({ index: 2, chunk_id: 7 })
    expect(saved.evidence).toEqual({})
  })

  it('keeps unsaved notes on save conflict and allows retry', async () => {
    const user = userEvent.setup()
    vi.mocked(api.saveReadingCard).mockRejectedValue(new Error('阅读卡片已在其他窗口更新'))
    mount()
    const note = await screen.findByPlaceholderText('用自己的话解释方法、证据和疑问')
    await user.type(note, 'Do not lose this note')
    await user.click(screen.getByRole('button', { name: '保存卡片' }))
    await screen.findByText('Error: 阅读卡片已在其他窗口更新')
    expect((note as HTMLTextAreaElement).value).toBe('Do not lose this note')
    expect(screen.getByText('有未保存修改')).toBeTruthy()
    expect((screen.getByRole('button', { name: /保存卡片/ }) as HTMLButtonElement).disabled).toBe(false)
  })
})
