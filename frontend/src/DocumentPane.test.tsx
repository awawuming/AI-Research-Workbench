import { createRef, useEffect, type ReactNode } from 'react'
import { act, render, screen, waitFor } from '@testing-library/react'
import { expect, it, vi } from 'vitest'
import { App } from 'antd'
import DocumentPane, { type DocumentPaneHandle } from './DocumentPane'
import { saveView } from './readingState'

vi.mock('react-pdf', () => ({
  pdfjs: { GlobalWorkerOptions: {} },
  Document: ({ children, onLoadSuccess }: { children: ReactNode; onLoadSuccess: (info: { numPages: number }) => void }) => {
    useEffect(() => { onLoadSuccess({ numPages: 5 }) }, [onLoadSuccess])
    return <div>{children}</div>
  },
  Page: ({ pageNumber, width, onRenderSuccess }: { pageNumber: number; width: number; onRenderSuccess: () => void }) => {
    useEffect(() => { onRenderSuccess() }, [pageNumber, width, onRenderSuccess])
    return <div data-testid="rendered-pdf-page">Page {pageNumber}</div>
  },
}))

it('restores after page rendering, then locates a same-page anchor and restores keyboard focus', async () => {
  vi.stubGlobal('requestAnimationFrame', (callback: FrameRequestCallback) => window.setTimeout(() => callback(0), 0))
  const ref = createRef<DocumentPaneHandle>()
  saveView(1, 17, { page: 2, zoom: 1.25, scrollTop: 321, scrollLeft: 12 })
  const { container } = render(<App><DocumentPane ref={ref} paperId={1} fileId={17} title="Source" /></App>)
  const stage = screen.getByLabelText('论文页面滚动区域')
  await waitFor(() => expect(stage.scrollTop).toBe(321))
  expect(screen.getByTestId('rendered-pdf-page').textContent).toBe('Page 2')
  act(() => ref.current?.restore({ page: 3, zoom: 1.5, scrollTop: 556, scrollLeft: 16 }))
  await waitFor(() => expect(stage.scrollTop).toBe(556))
  expect(screen.getByTestId('rendered-pdf-page').textContent).toBe('Page 3')
  Object.defineProperty(stage, 'clientHeight', { value: 200 })
  Object.defineProperty(container.querySelector('.reader-page-wrap'), 'clientHeight', { value: 1000 })
  act(() => ref.current?.locate({ page: 3, rects: [[.1, .5, .8, .6]] }))
  await waitFor(() => expect(stage.scrollTop).toBe(450))
  expect(document.activeElement).toBe(stage)
  expect((container.querySelector('.evidence-mark') as HTMLElement).style.top).toBe('50%')
})
