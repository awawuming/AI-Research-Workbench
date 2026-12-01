import { Button, Space } from 'antd'
import { createPortal } from 'react-dom'
import type { SelectionAction, TextSelection } from './api'

export interface ToolbarSelection { value: TextSelection; left: number; top: number }
export default function SelectionToolbar({ selection, onAction, onClose }: {
  selection: ToolbarSelection; onAction: (selection: TextSelection, action: SelectionAction) => void; onClose: () => void
}) {
  return createPortal(<div role="toolbar" aria-label="选中文字操作" className="selection-toolbar"
    style={{ left: selection.left, top: selection.top }} onMouseDown={event => event.preventDefault()}>
    <Space size={4} wrap>
      <Button size="small" onClick={() => onAction(selection.value, 'explain')}>解释</Button>
      <Button size="small" onClick={() => onAction(selection.value, 'question')}>提问</Button>
      <Button size="small" onClick={() => onAction(selection.value, 'note')}>加笔记</Button>
      <Button size="small" onClick={() => {
        if (navigator.clipboard) void navigator.clipboard.writeText(selection.value.text).catch(() => {})
        else document.execCommand('copy')
      }}>复制</Button>
      <Button size="small" type="text" aria-label="关闭选字菜单" onClick={onClose}>×</Button>
    </Space>
  </div>, document.body)
}
