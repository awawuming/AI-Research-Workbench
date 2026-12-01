import { fireEvent, render, screen } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import SelectionToolbar from './SelectionToolbar'

it('preserves the text selection on pointer-down and forwards the exact versioned source', () => {
  const action = vi.fn(), selection = { paper_id: 2, file_id: 17, page: 3, text: 'Selected scientific text' }
  render(<SelectionToolbar selection={{ value: selection, left: 20, top: 40 }} onAction={action} onClose={vi.fn()} />)
  const toolbar = screen.getByRole('toolbar', { name: '选中文字操作' })
  expect(fireEvent.mouseDown(toolbar)).toBe(false)
  fireEvent.mouseMove(toolbar)
  expect(screen.getByRole('toolbar')).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: /解\s*释/ }))
  expect(action).toHaveBeenCalledWith(selection, 'explain')
})
