import { afterEach, vi } from 'vitest'
import { cleanup } from '@testing-library/react'

afterEach(cleanup)
Object.defineProperty(window, 'matchMedia', { writable: true, value: vi.fn().mockImplementation(() => ({
  matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
})) })
vi.stubGlobal('ResizeObserver', class { observe() {} unobserve() {} disconnect() {} })
// jsdom has no pseudo-element layout; Ant Design only needs ordinary computed styles here.
const originalStyle = window.getComputedStyle
window.getComputedStyle = (element: Element) => originalStyle(element)
