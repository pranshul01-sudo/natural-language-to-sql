import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, vi } from 'vitest'

// jsdom has no layout: every element is 0 pixels wide, and Recharts then draws nothing.
globalThis.ResizeObserver = class {
  observe() {}
  unobserve() {}
  disconnect() {}
}
Object.defineProperty(HTMLElement.prototype, 'clientWidth', { value: 600 })
Object.defineProperty(HTMLElement.prototype, 'clientHeight', { value: 300 })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
