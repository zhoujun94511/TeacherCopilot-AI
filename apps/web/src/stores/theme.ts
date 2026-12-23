import { defineStore } from 'pinia'
import { computed, ref, watch } from 'vue'

const THEME_KEY = 'tc_theme_mode'
export type ThemeMode = 'light' | 'dark' | 'system'

function systemPrefersDark(): boolean {
  return typeof window !== 'undefined' && typeof window.matchMedia === 'function'
    ? window.matchMedia('(prefers-color-scheme: dark)').matches
    : false
}

export const useThemeStore = defineStore('theme', () => {
  const saved =
    (typeof localStorage !== 'undefined' && typeof localStorage.getItem === 'function'
      ? (localStorage.getItem(THEME_KEY) as ThemeMode | null)
      : null) || 'light'
  const mode = ref<ThemeMode>(saved)
  const systemDark = ref<boolean>(systemPrefersDark())
  const resolved = computed<'light' | 'dark'>(() =>
    mode.value === 'system' ? (systemDark.value ? 'dark' : 'light') : mode.value
  )

  function applyTheme(next: ThemeMode) {
    const isDark = next === 'dark' || (next === 'system' && systemDark.value)
    document.documentElement.classList.toggle('dark', isDark)
    if (typeof localStorage !== 'undefined' && typeof localStorage.setItem === 'function') {
      localStorage.setItem(THEME_KEY, next)
    }
  }

  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    const mql = window.matchMedia('(prefers-color-scheme: dark)')
    const onSchemeChange = (e: MediaQueryListEvent) => {
      systemDark.value = e.matches
      if (mode.value === 'system') {
        applyTheme('system')
      }
    }
    if (typeof mql.addEventListener === 'function') {
      mql.addEventListener('change', onSchemeChange)
    } else if (typeof mql.addListener === 'function') {
      mql.addListener(onSchemeChange)
    }
  }

  watch(mode, (val) => applyTheme(val), { immediate: true })

  function setMode(next: ThemeMode) {
    mode.value = next
    applyTheme(next)
  }

  function toggle() {
    mode.value = resolved.value === 'light' ? 'dark' : 'light'
    applyTheme(mode.value)
  }

  return { mode, resolved, setMode, toggle }
})
