import { describe, it, expect, beforeEach, vi } from 'vitest'
import { createPinia, setActivePinia } from 'pinia'
import { useThemeStore } from '@/stores/theme'

function createMemoryStorage(): Storage {
  const store = new Map<string, string>()
  return {
    get length() {
      return store.size
    },
    clear: () => store.clear(),
    getItem: (k: string) => store.get(k) ?? null,
    key: (i: number) => Array.from(store.keys())[i] ?? null,
    removeItem: (k: string) => {
      store.delete(k)
    },
    setItem: (k: string, v: string) => {
      store.set(k, v)
    }
  }
}

describe('useThemeStore', () => {
  beforeEach(() => {
    vi.stubGlobal('localStorage', createMemoryStorage())
    document.documentElement.classList.remove('dark')
    setActivePinia(createPinia())
  })

  it('toggles between light and dark themes and updates html.dark class', () => {
    const theme = useThemeStore()
    expect(theme.mode).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)

    theme.toggle()
    expect(theme.mode).toBe('dark')
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(localStorage.getItem('tc_theme_mode')).toBe('dark')

    theme.toggle()
    expect(theme.mode).toBe('light')
    expect(document.documentElement.classList.contains('dark')).toBe(false)
  })
})
