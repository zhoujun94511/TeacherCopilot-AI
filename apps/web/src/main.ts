import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import '@/assets/styles/tokens.css'
import App from './App.vue'
import router, { reloadOnceOnStaleChunk } from './router'
import { setTokenSyncHandler, setUnauthorizedHandler, setWorkspaceSyncHandler } from '@/api/client/http'

if (typeof window !== 'undefined') {
  window.addEventListener('vite:preloadError', (event) => {
    event.preventDefault()
    reloadOnceOnStaleChunk()
  })
}
import { t } from '@/i18n'
import { isPublicSharePath, shouldRedirectToLoginOnUnauthorized, useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'

const app = createApp(App)
const pinia = createPinia()
app.use(pinia)
app.use(router)
app.use(ElementPlus)

setUnauthorizedHandler((hadSession = true) => {
  const auth = useAuthStore(pinia)
  const feedback = useFeedbackStore(pinia)
  auth.clearLocalSession()
  const currentPath = router.currentRoute.value.path
  if (isPublicSharePath(currentPath)) {
    return
  }
  if (hadSession) {
    feedback.warning(t('pages.main_session_expired_please_sign'))
  }
  if (shouldRedirectToLoginOnUnauthorized(currentPath)) {
    void router.replace('/login')
  }
})

setTokenSyncHandler((accessToken: string) => {
  const auth = useAuthStore(pinia)
  auth.syncAccessTokenFromRefresh(accessToken)
})

setWorkspaceSyncHandler((wsId: string) => {
  const auth = useAuthStore(pinia)
  auth.syncWorkspaceFromRefresh(wsId)
})

app.mount('#app')
