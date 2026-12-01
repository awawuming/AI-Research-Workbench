export interface ViewState { page: number; zoom: number; scrollTop: number; scrollLeft: number }
export const defaultView: ViewState = { page: 1, zoom: 1, scrollTop: 0, scrollLeft: 0 }

export function loadView(paperId: number, fileId: number): ViewState {
  try {
    const value = JSON.parse(sessionStorage.getItem(`reading-view:${paperId}:${fileId}`) ?? 'null')
    if (value && Number.isInteger(value.page) && value.page > 0 && Number.isFinite(value.zoom)) {
      return { page: value.page, zoom: Math.max(.65, Math.min(2, value.zoom)),
        scrollTop: Math.max(0, Number(value.scrollTop) || 0), scrollLeft: Math.max(0, Number(value.scrollLeft) || 0) }
    }
  } catch { /* Storage unavailable; keep reading without persistence. */ }
  return { ...defaultView }
}

export function saveView(paperId: number, fileId: number, state: ViewState) {
  try { sessionStorage.setItem(`reading-view:${paperId}:${fileId}`, JSON.stringify(state)) }
  catch { /* A full/disabled store must not interrupt reading. */ }
}
