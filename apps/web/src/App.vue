<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import zhCn from 'element-plus/es/locale/lang/zh-cn'
import en from 'element-plus/es/locale/lang/en'
import AppToastStack from '@/components/common/AppToastStack.vue'
import { useI18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'

const { locale } = useI18n()
const router = useRouter()
const auth = useAuthStore()
const epLocale = computed(() => (locale.value === 'en-US' ? en : zhCn))

let teardownStorageSync: (() => void) | null = null

onMounted(() => {
  teardownStorageSync = auth.setupStorageSync(() => {
    const currentPath = router.currentRoute.value.path
    if (currentPath !== '/login' && !currentPath.startsWith('/share/')) {
      void router.replace('/login')
    }
  })
})

onBeforeUnmount(() => {
  teardownStorageSync?.()
  teardownStorageSync = null
})
</script>

<template>
  <el-config-provider :locale="epLocale">
    <router-view />
    <AppToastStack />
  </el-config-provider>
</template>
