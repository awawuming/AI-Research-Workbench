export interface ViewState { page: number; zoom: number; scrollTop: number; scrollLeft: number }
export const defaultView: ViewState = { page: 1, zoom: 1, scrollTop: 0, scrollLeft: 0 }

export function loadView(paperId: number, fileId: number, scope = 'document'): ViewState {
  try {
    const key = `reading-view:${paperId}:${fileId}${scope === 'document' ? '' : `:${scope}`}`
    const value = JSON.parse(sessionStorage.getItem(key) ?? sessionStorage.getItem(`reading-view:${paperId}:${fileId}`) ?? 'null')
    if (value && Number.isInteger(value.page) && value.page > 0 && Number.isFinite(value.zoom)) {
      return { page: value.page, zoom: Math.max(.65, Math.min(2, value.zoom)),
        scrollTop: Math.max(0, Number(value.scrollTop) || 0), scrollLeft: Math.max(0, Number(value.scrollLeft) || 0) }
    }
  } catch { /* Storage unavailable; keep reading without persistence. */ }
  return { ...defaultView }
}

export function saveView(paperId: number, fileId: number, state: ViewState, scope = 'document') {
  try { sessionStorage.setItem(`reading-view:${paperId}:${fileId}${scope === 'document' ? '' : `:${scope}`}`, JSON.stringify(state)) }
  catch { /* A full/disabled store must not interrupt reading. */ }
}

export interface WorkspaceState { documents: { paper_id: number; file_id: number; title: string }[]; active: string | null; pinned: string | null }
export function loadWorkspace(ownerId: number): WorkspaceState {
  try {
    const value = JSON.parse(sessionStorage.getItem(`research-workspace:${ownerId}`) ?? 'null')
    if (Array.isArray(value?.documents)) return {
      documents: value.documents.filter((p: { paper_id: number; file_id: number; title: string }) =>
        Number.isInteger(p.paper_id) && p.paper_id > 0 && Number.isInteger(p.file_id) && p.file_id > 0 && typeof p.title === 'string').slice(-8),
      active: typeof value.active === 'string' ? value.active : null,
      pinned: typeof value.pinned === 'string' ? value.pinned : null,
    }
  } catch { /* Invalid browser state does not affect stored papers. */ }
  return { documents: [], active: null, pinned: null }
}
export function saveWorkspace(ownerId: number, value: WorkspaceState) {
  try { sessionStorage.setItem(`research-workspace:${ownerId}`, JSON.stringify(value)) } catch { /* Optional persistence. */ }
}
