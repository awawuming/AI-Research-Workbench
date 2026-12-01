import { App } from 'antd'
import { beforeEach, expect, it, vi } from 'vitest'
import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import ModelSettings from './ModelSettings'
import { api, type AnalysisSettings } from './api'

vi.mock('./api', async original => ({ ...await original<typeof import('./api')>(), api: {
  analysisSettings: vi.fn(), saveAnalysisSettings: vi.fn(), checkAnalysis: vi.fn(),
} }))
const settings: AnalysisSettings = { enabled: false, provider: 'deepseek', base_url: 'https://api.deepseek.com',
  model: 'deepseek-flash', protocol: 'chat', timeout: 90, stream: true, use_proxy: false,
  has_api_key: false, revision: 1, usage_note: 'usage', presets: {
    deepseek: { base_url: 'https://api.deepseek.com', model: 'deepseek-flash', key_env: 'DEEPSEEK_API_KEY' },
    custom: { base_url: '', model: '', key_env: 'ARW_ANALYSIS_API_KEY' },
    opencode: { base_url: 'https://opencode.ai/inference/openai/v1', model: '', key_env: 'OPENCODE_API_KEY' },
    'opencode-go': { base_url: 'https://opencode.ai/inference/go/openai/v1', model: '', key_env: 'OPENCODE_API_KEY' },
  } }
beforeEach(() => { vi.clearAllMocks(); vi.mocked(api.analysisSettings).mockResolvedValue(settings) })

it('sends the key only when saving, then clears the password field without browser storage', async () => {
  const user = userEvent.setup()
  vi.mocked(api.saveAnalysisSettings).mockResolvedValue({ ...settings, has_api_key: true })
  render(<App><ModelSettings open onClose={vi.fn()} /></App>)
  const key = await screen.findByLabelText('API Key')
  await user.type(key, 'private-sample-key')
  await user.click(screen.getByRole('button', { name: '保存设置' }))
  await waitFor(() => expect(api.saveAnalysisSettings).toHaveBeenCalledTimes(1))
  const body = vi.mocked(api.saveAnalysisSettings).mock.calls[0][0]
  expect(body.api_key).toBe('private-sample-key')
  expect(Object.keys(body)).not.toContain('has_api_key')
  await waitFor(() => expect((key as HTMLInputElement).value).toBe(''))
  for (const store of [localStorage, sessionStorage]) for (const name of Object.keys(store)) {
    expect(store.getItem(name)).not.toContain('private-sample-key')
  }
})
