import { beforeEach, describe, expect, it, vi } from 'vitest'
import { defaultView, loadView, saveView, loadWorkspace, saveWorkspace } from './readingState'

beforeEach(() => sessionStorage.clear())
describe('version-scoped reading positions', () => {
  it('keeps independent pages, zoom and scrolling for each file version', () => {
    const first = { page: 4, zoom: 1.25, scrollTop: 520, scrollLeft: 30 }
    saveView(1, 10, first)
    saveView(1, 11, { ...first, page: 2 })
    expect(loadView(1, 10)).toEqual(first)
    expect(loadView(1, 11).page).toBe(2)
    expect(loadView(2, 10)).toEqual(defaultView)
  })
  it('survives corrupt or unavailable session storage', () => {
    sessionStorage.setItem('reading-view:1:10', 'broken')
    expect(loadView(1, 10)).toEqual(defaultView)
    const fail = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw Error('quota') })
    expect(() => saveView(1, 10, defaultView)).not.toThrow()
    fail.mockRestore()
  })
  it('keeps primary and auxiliary views separate and reopens the workspace document list', () => {
    saveView(1, 10, { ...defaultView, page: 4 }, 'primary')
    saveView(1, 10, { ...defaultView, page: 2 })
    expect(loadView(1, 10, 'primary').page).toBe(4)
    expect(loadView(1, 10).page).toBe(2)
    const workspace = { documents: [{ paper_id: 2, file_id: 12, title: 'Reference' }], active: '2:12', pinned: null }
    saveWorkspace(1, workspace)
    expect(loadWorkspace(1)).toEqual(workspace)
    expect(loadWorkspace(2).documents).toEqual([])
  })
})
