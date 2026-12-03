import { Alert, Button, Checkbox, Form, Input, InputNumber, Modal, Select, Space, Switch, Typography } from 'antd'
import { useEffect, useState } from 'react'
import { api, type AnalysisSettings, type AnalysisSettingsInput } from './api'

export default function ModelSettings({ open, onClose, onSaved }: {
  open: boolean; onClose: () => void; onSaved?: () => void
}) {
  const [form] = Form.useForm<AnalysisSettingsInput>()
  const [settings, setSettings] = useState<AnalysisSettings | null>(null)
  const [busy, setBusy] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [feedback, setFeedback] = useState<string | null>(null)
  const provider = Form.useWatch('provider', form)
  const baseUrl = Form.useWatch('base_url', form)
  useEffect(() => {
    if (!open) return
    let active = true
    api.analysisSettings().then(value => {
      if (!active) return
      setSettings(value); form.setFieldsValue({ ...value, api_key: '', clear_key: false }); setDirty(false)
    }).catch(e => { if (active) setFeedback(String(e)) })
    return () => { active = false }
  }, [open, form])
  const close = () => { form.resetFields(); setFeedback(null); onClose() }
  const save = async () => {
    let value: AnalysisSettingsInput
    try { value = await form.validateFields() } catch { return }
    setBusy(true); setFeedback(null)
    try {
      const body: AnalysisSettingsInput = { enabled: value.enabled, provider: value.provider,
        base_url: value.base_url, model: value.model || '', protocol: value.protocol, timeout: value.timeout,
        stream: value.stream, use_proxy: value.use_proxy, clear_key: value.clear_key,
        ...(value.api_key?.trim() ? { api_key: value.api_key.trim() } : {}) }
      const result = await api.saveAnalysisSettings(body)
      setSettings(result); setDirty(false); form.setFieldsValue({ api_key: '', clear_key: false })
      setFeedback('设置已保存。Key 只保存在后端，不会显示或导出。'); onSaved?.()
    } catch (e) { setFeedback(String(e)) } finally { setBusy(false) }
  }
  const check = async () => {
    setBusy(true)
    try { setFeedback((await api.checkAnalysis()).message) }
    catch (e) { setFeedback(String(e)) } finally { setBusy(false) }
  }
  return <Modal open={open} onCancel={close} footer={null} title="双 AI 分工与分析 API" width="min(660px, calc(100vw - 32px))">
    <Typography.Paragraph>本地 embedding 负责论文向量化和检索；以下 API 负责选字解释、文章审阅与跨论文分析。</Typography.Paragraph>
    <Typography.Paragraph type="secondary">分析仅发送界面可预览的原文片段。原始 PDF、笔记和来源记录保存在本地。</Typography.Paragraph>
    {feedback && <Alert title={feedback} type="info" style={{ marginBottom: 12 }} />}
    {provider === 'opencode-go' && <Alert type="warning" title={settings?.usage_note} style={{ marginBottom: 12 }} />}
    <Form form={form} layout="vertical" onValuesChange={() => setDirty(true)} disabled={busy}>
      <Form.Item name="enabled" label="启用远程分析" valuePropName="checked"><Switch /></Form.Item>
      <Form.Item name="provider" label="服务提供方" rules={[{ required: true }]}>
        <Select virtual={false} onChange={value => {
          const preset = settings?.presets[value as AnalysisSettingsInput['provider']]
          if (preset) form.setFieldsValue({ base_url: preset.base_url, model: preset.model, api_key: '', protocol: 'chat' })
        }} options={[{ value: 'deepseek', label: 'DeepSeek' }, { value: 'opencode', label: 'OpenCode Console（按量）' },
          { value: 'opencode-go', label: 'OpenCode Go（需核对适用性）' }, { value: 'custom', label: '通用兼容 API' }]} />
      </Form.Item>
      <Form.Item name="base_url" label="API 根地址" rules={[{ required: true }]}><Input placeholder="https://api.deepseek.com" autoComplete="off" /></Form.Item>
      <Form.Item name="model" label="模型名称"><Input placeholder="填写账户可用的模型 ID" /></Form.Item>
      <Form.Item name="api_key" label={`API Key${settings?.has_api_key && provider === settings.provider && baseUrl === settings.base_url ? '（后端已配置，当前服务留空保留）' : ''}`}>
        <Input.Password placeholder="仅在需要设置或更换时填写" autoComplete="new-password" />
      </Form.Item>
      <Form.Item name="clear_key" valuePropName="checked"><Checkbox>清除后端保存的 Key（环境变量不受影响）</Checkbox></Form.Item>
      <Space align="start" size="large" wrap>
        <Form.Item name="protocol" label="接口协议"><Select style={{ width: 180 }} options={[
          { value: 'chat', label: 'Chat Completions' }, { value: 'responses', label: 'Responses' }]} /></Form.Item>
        <Form.Item name="timeout" label="超时 / 秒"><InputNumber min={10} max={180} /></Form.Item>
        <Form.Item name="stream" label="流式输出" valuePropName="checked"><Switch /></Form.Item>
      </Space>
      <Form.Item name="use_proxy" valuePropName="checked"><Checkbox>远程 API 使用后端环境代理（本地 embedding 仍直连）</Checkbox></Form.Item>
      <Space wrap><Button type="primary" onClick={() => void save()} loading={busy}>保存设置</Button>
        <Button onClick={() => void check()} disabled={dirty || !settings?.enabled} loading={busy}>测试连接（少量请求）</Button></Space>
    </Form>
  </Modal>
}
