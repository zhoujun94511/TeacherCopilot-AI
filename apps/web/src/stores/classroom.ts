import { defineStore } from 'pinia'
import { ref } from 'vue'
import { coreBusinessApi, type ClassItem } from '@/api/modules/coreBusiness'

export const useClassroomStore = defineStore('classroom', () => {
  const classes = ref<ClassItem[]>([])
  const activeClassId = ref<string>('')
  const loading = ref(false)
  let inFlight: Promise<void> | null = null
  let fetchSeq = 0

  async function fetchClasses(force = false) {
    if (!force && classes.value.length > 0) {
      return
    }
    if (inFlight && !force) {
      return inFlight
    }
    const seq = ++fetchSeq
    loading.value = true
    const req = (async () => {
      try {
        const fetched = await coreBusinessApi.listClasses()
        if (seq !== fetchSeq) return
        classes.value = fetched
        if (!activeClassId.value && classes.value.length > 0) {
          activeClassId.value = classes.value[0].id
        } else if (activeClassId.value && !classes.value.some((c) => c.id === activeClassId.value)) {
          activeClassId.value = classes.value[0]?.id || ''
        }
      } finally {
        if (seq === fetchSeq) {
          loading.value = false
          inFlight = null
        }
      }
    })()
    inFlight = req
    return req
  }

  function reset() {
    fetchSeq += 1
    classes.value = []
    activeClassId.value = ''
    loading.value = false
    inFlight = null
  }

  return { classes, activeClassId, loading, fetchClasses, reset }
})
