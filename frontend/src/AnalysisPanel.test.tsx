import { App } from 'antd'
import { act, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, expect, it, vi } from 'vitest'
import AnalysisPanel from './AnalysisPanel'
import { api, type AnalysisResult } from './api'

vi.mock('./api', async original => ({ ...await original<typeof import('./api')>(), api: {
  analysisHistory: vi.fn(), analyze: vi.fn(), cancelAnalysis: vi.fn().mockResolvedValue({}), analysisExportUrl: () => '/run.md',
} }))
const result: AnalysisResult = { id: 1, mode: 'question', paper_ids: [1], question: 'why', provider: 'test', model: 'model',
  status: 'complete', answer: 'Grounded answer [1]', sources: [{ index: 1, paper_id: 1, paper_title: 'Paper',
    paper_file_id: 11, file_sha256: 'abc', page: 2, quote: 'Original passage', rects: [] }] }
beforeEach(() => { vi.clearAllMocks(); vi.mocked(api.analysisHistory).mockResolvedValue([]) })

it('keeps streamed text provisional until the final referenced result arrives', async () => {
  vi.mocked(api.analyze).mockImplementation(async (_, cb) => {
    cb.onStart({ ...result, status: 'running', answer: '' }); cb.onToken('provisional text'); cb.onDone(result)
  })
  const user = userEvent.setup()
  render(<App><AnalysisPanel ownerId={1} papers={[{ paper_id: 1, file_id: 11, title: 'Paper' }]}
    onLocate={vi.fn()} onSettings={vi.fn()} /></App>)
  await user.type(screen.getByRole('textbox', { name: '分析问题' }), 'why')
  await user.click(screen.getByRole('button', { name: '开始分析' }))
  await screen.findByText('Grounded answer [1]')
  expect(screen.queryByText('provisional text')).toBeNull()
  expect(screen.getByText('引用编号有效 · 内容需核对')).toBeTruthy()
})

it('cancels an active run and ignores late completion callbacks', async () => {
  let complete: (run: AnalysisResult) => void = () => {}
  let finish: () => void = () => {}
  vi.mocked(api.analyze).mockImplementation(async (_, cb) => {
    cb.onStart({ ...result, status: 'running' }); complete = cb.onDone
    await new Promise<void>(resolve => { finish = resolve })
  })
  const user = userEvent.setup()
  render(<App><AnalysisPanel ownerId={1} papers={[{ paper_id: 1, file_id: 11, title: 'Paper' }]}
    onLocate={vi.fn()} onSettings={vi.fn()} /></App>)
  await user.click(screen.getByRole('button', { name: '开始分析' }))
  await screen.findByRole('button', { name: '取消分析' })
  await user.click(screen.getByRole('button', { name: '取消分析' }))
  await act(async () => { complete(result); finish() })
  await waitFor(() => expect(api.cancelAnalysis).toHaveBeenCalledWith(1))
  expect(screen.queryByText('Grounded answer [1]')).toBeNull()
})
