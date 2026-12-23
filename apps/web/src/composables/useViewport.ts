import { computed, onBeforeUnmount, onMounted, ref } from 'vue'

export type ScreenSize = 'sm' | 'md' | 'lg' | 'xl'

export function useViewport() {
  const width = ref(typeof window !== 'undefined' ? window.innerWidth : 1280)

  function onResize() {
    width.value = window.innerWidth
  }

  onMounted(() => {
    window.addEventListener('resize', onResize, { passive: true })
  })

  onBeforeUnmount(() => {
    window.removeEventListener('resize', onResize)
  })

  const screenSize = computed<ScreenSize>(() => {
    if (width.value < 768) return 'sm'
    if (width.value < 1200) return 'md'
    if (width.value < 1600) return 'lg'
    return 'xl'
  })

  const isMobile = computed(() => screenSize.value === 'sm')
  const isTablet = computed(() => screenSize.value === 'md')
  const isDesktop = computed(() => screenSize.value === 'lg' || screenSize.value === 'xl')
  const isWide = computed(() => screenSize.value === 'xl')

  return { width, screenSize, isMobile, isTablet, isDesktop, isWide }
}
