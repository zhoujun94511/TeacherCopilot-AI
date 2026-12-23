<script setup lang="ts">
import { computed, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import axios from 'axios'
import { ElMessageBox } from 'element-plus'
import { useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { useI18n } from '@/i18n'
import {
  aiProvidersApi,
  type ProviderItem,
  type ProviderPayload,
  type ProviderPresetItem
} from '@/api/modules/aiProviders'
import ProviderPresetSelector from '@/components/business/ai/ProviderPresetSelector.vue'
import ProviderConfigDialog from '@/components/business/ai/ProviderConfigDialog.vue'
import ProviderListPanel from '@/components/business/ai/ProviderListPanel.vue'
import AiChatPanel from '@/components/business/ai/AiChatPanel.vue'
import GradingStudioPanel, { type GradingTaskRow } from '@/components/business/ai/GradingStudioPanel.vue'
import GradingReviewDrawer from '@/components/business/ai/GradingReviewDrawer.vue'

const { t, locale } = useI18n()
const auth = useAuthStore()
const route = useRoute()
const router = useRouter()

const VALID_TABS = new Set(['chat', 'grading', 'providers'])
function normalizeTab(raw: unknown): string {
  const val = Array.isArray(raw) ? raw[0] : raw
  return typeof val === 'string' && VALID_TABS.has(val) ? val : 'chat'
}

const routeConversationId = computed(() => {
  const raw = route.query.conversationId
  const val = Array.isArray(raw) ? raw[0] : raw
  return typeof val === 'string' ? val : ''
})

function onConsumedConversationId(consumedId?: string) {
  if (!route.query.conversationId) return
  if (consumedId && routeConversationId.value && routeConversationId.value !== consumedId) return
  const nextQuery = { ...route.query }
  delete nextQuery.conversationId
  void router.replace({ query: nextQuery })
}

let loadSeq = 0
let tasksSeq = 0
let providersSeq = 0
let presetsSeq = 0
let tasksInFlight: Promise<boolean> | null = null

watch(locale, async () => {
  const seq = ++presetsSeq
  try {
    const list = await aiProvidersApi.listPresets()
    if (seq === presetsSeq) {
      presets.value = list
    }
  } catch {
    // ignore transient reload failure
  }
})

const activeTab = ref(normalizeTab(route.query.tab))

watch(
  () => route.query.tab,
  (tabQuery) => {
    const next = normalizeTab(tabQuery)
    if (activeTab.value !== next) {
      activeTab.value = next
    }
  }
)

watch(activeTab, (tab) => {
  const current = normalizeTab(route.query.tab)
  if (current !== tab || !route.query.tab) {
    const nextQuery: Record<string, string> = { tab }
    if (tab === 'chat' && routeConversationId.value) {
      nextQuery.conversationId = routeConversationId.value
    }
    void router.replace({ query: nextQuery })
  }
})
const presets = ref<ProviderPresetItem[]>([])
const providers = ref<ProviderItem[]>([])
const tasks = ref<GradingTaskRow[]>([])
const loading = ref(false)

const dialogVisible = ref(false)
const editingProvider = ref<ProviderItem | null>(null)
const selectedPreset = ref<ProviderPresetItem | null>(null)

const reviewDrawerOpen = ref(false)
const reviewTaskId = ref('')

const nextReviewTaskId = computed(() => {
  const pending = tasks.value.filter((t) => t.status === 'review_required' && t.id !== reviewTaskId.value)
  const flagged = pending.find((t) => (t.low_confidence_count || 0) > 0)
  return flagged?.id || pending[0]?.id || ''
})

async function loadAll() {
  const seq = ++loadSeq
  const tSeq = ++tasksSeq
  const provSeq = ++providersSeq
  const pSeq = ++presetsSeq
  const wsId = auth.activeWorkspaceId
  loading.value = true
  try {
    const [presetRes, provRes, taskRes] = await Promise.allSettled([
      aiProvidersApi.listPresets(),
      aiProvidersApi.listProviders(),
      httpClient.get<ApiEnvelope<{ items: GradingTaskRow[] }>>('/ai/tasks', { params: { limit: 200 } })
    ])
    if (seq !== loadSeq || auth.activeWorkspaceId !== wsId) return
    let nonCancelFailed = 0
    if (presetRes.status === 'fulfilled') {
      if (pSeq === presetsSeq) presets.value = presetRes.value
    } else if (!axios.isCancel(presetRes.reason)) {
      nonCancelFailed += 1
    }
    if (provRes.status === 'fulfilled') {
      if (provSeq === providersSeq) providers.value = provRes.value
    } else if (!axios.isCancel(provRes.reason)) {
      nonCancelFailed += 1
    }
    if (taskRes.status === 'fulfilled') {
      if (tSeq === tasksSeq) tasks.value = taskRes.value.data.data.items
    } else if (!axios.isCancel(taskRes.reason)) {
      nonCancelFailed += 1
    }
    if (nonCancelFailed > 0) {
      useFeedbackStore().error(t('pages.action_failed'))
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

async function loadProvidersOnly() {
  const seq = ++providersSeq
  const wsId = auth.activeWorkspaceId
  try {
    const provList = await aiProvidersApi.listProviders()
    if (seq !== providersSeq || auth.activeWorkspaceId !== wsId) return
    providers.value = provList
  } catch (err: unknown) {
    if (seq === providersSeq && auth.activeWorkspaceId === wsId && !axios.isCancel(err)) {
      useFeedbackStore().error(t('pages.action_failed'))
    }
  }
}

async function loadTasksOnly(force = false): Promise<boolean> {
  if (!force && tasksInFlight) return tasksInFlight
  const seq = ++tasksSeq
  const wsId = auth.activeWorkspaceId
  let req: Promise<boolean> | null = null
  req = (async () => {
    try {
      const taskResp = await httpClient.get<ApiEnvelope<{ items: GradingTaskRow[] }>>('/ai/tasks', {
        params: { limit: 200 }
      })
      if (seq !== tasksSeq || auth.activeWorkspaceId !== wsId) return true
      tasks.value = taskResp.data.data.items
      return true
    } catch (err: unknown) {
      if (force && seq === tasksSeq && auth.activeWorkspaceId === wsId && !axios.isCancel(err)) {
        useFeedbackStore().error(t('pages.action_failed'))
      }
      return false
    } finally {
      if (tasksInFlight === req) {
        tasksInFlight = null
      }
    }
  })()
  tasksInFlight = req
  return req
}

function openCreateWithPreset(preset: ProviderPresetItem) {
  editingProvider.value = null
  selectedPreset.value = preset
  dialogVisible.value = true
}

function openCreateCustom() {
  editingProvider.value = null
  selectedPreset.value = null
  dialogVisible.value = true
}

function openEdit(item: ProviderItem) {
  selectedPreset.value = null
  editingProvider.value = item
  dialogVisible.value = true
}

function openReviewDrawer(taskId: string) {
  reviewTaskId.value = taskId
  reviewDrawerOpen.value = true
}

const savingProvider = ref(false)
const actingProviderId = ref<string | null>(null)

async function onSaveProvider(payload: ProviderPayload, editingId?: string) {
  if (savingProvider.value) return
  savingProvider.value = true
  try {
    if (editingId) {
      await aiProvidersApi.updateProvider(editingId, payload)
      useFeedbackStore().success(t('pages.ai_assistant_provider_updated'))
    } else {
      await aiProvidersApi.createProvider(payload)
      useFeedbackStore().success(t('pages.ai_assistant_provider_added'))
    }
    dialogVisible.value = false
    await loadProvidersOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    savingProvider.value = false
  }
}

async function onActivate(id: string) {
  if (actingProviderId.value) return
  actingProviderId.value = id
  try {
    await aiProvidersApi.activateProvider(id)
    useFeedbackStore().success(t('pages.ai_assistant_default_provider_updated'))
    await loadProvidersOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingProviderId.value = null
  }
}

async function onTest(id: string) {
  if (actingProviderId.value) return
  actingProviderId.value = id
  try {
    const res = await aiProvidersApi.testProvider(id)
    if (res.ready) {
      const latencySuffix =
        typeof res.latency_ms === 'number' && Number.isFinite(res.latency_ms)
          ? ` (${res.latency_ms}ms)`
          : ''
      const detail = `${t('pages.ai_assistant_verified')}${latencySuffix}`
      useFeedbackStore().success(detail)
    } else {
      const fallbackErr =
        typeof res.status_code === 'number'
          ? t('aligned.providerTestFailedWithStatus', { status: res.status_code })
          : t('aligned.providerTestFailed')
      useFeedbackStore().error(res.message || fallbackErr)
    }
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingProviderId.value = null
  }
}

async function onDelete(item: ProviderItem) {
  if (actingProviderId.value) return
  try {
    await ElMessageBox.confirm(
      t('pages.ai_assistant_delete_provider', { p0: item.name }),
      t('pages.ai_assistant_confirm_delete'),
      { type: 'warning' }
    )
  } catch {
    return
  }
  actingProviderId.value = item.id
  try {
    await aiProvidersApi.deleteProvider(item.id)
    useFeedbackStore().success(t('pages.classes_students_deleted'))
    await loadProvidersOnly()
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    useFeedbackStore().error(msg || t('pages.action_failed'))
  } finally {
    actingProviderId.value = null
  }
}

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    loadSeq += 1
    tasksSeq += 1
    providersSeq += 1
    tasksInFlight = null
    providers.value = []
    tasks.value = []
    reviewDrawerOpen.value = false
    reviewTaskId.value = ''
    dialogVisible.value = false
    editingProvider.value = null
    selectedPreset.value = null
    onConsumedConversationId()
    if (wsId) {
      void loadAll()
    }
  }
)

onMounted(loadAll)
</script>

<template>
  <section aria-labelledby="ai-title">
    <h1 id="ai-title" class="page-heading">{{ t('pages.ai_assistant_ai_copilot') }}</h1>

    <el-tabs v-model="activeTab">
      <el-tab-pane :label="t('pages.ai_assistant_ai_chat')" name="chat">
        <AiChatPanel
          :providers="providers"
          :initial-conversation-id="routeConversationId"
          @consumed-conversation-id="onConsumedConversationId"
          @open-providers="activeTab = 'providers'"
        />
      </el-tab-pane>

      <el-tab-pane :label="t('pages.ai_assistant_ai_grading')" name="grading" lazy>
        <GradingStudioPanel
          :providers="providers"
          :tasks="tasks"
          :active="activeTab === 'grading'"
          :refresh-tasks="loadTasksOnly"
          @refresh="loadTasksOnly(true)"
          @review="openReviewDrawer"
          @open-providers="activeTab = 'providers'"
        />
      </el-tab-pane>

      <el-tab-pane :label="t('pages.ai_assistant_model_providers')" name="providers" lazy>
        <div class="card">
          <div class="card-header-row">
            <h3>{{ t('pages.ai_assistant_quick_add_provider') }}</h3>
            <el-button size="small" plain @click="openCreateCustom">
              {{ t('pages.provider_config_custom_endpoint_btn') }}
            </el-button>
          </div>
          <ProviderPresetSelector
            :presets="presets"
            :selected-key="selectedPreset?.key"
            @select="openCreateWithPreset"
          />
        </div>
        <div class="card">
          <h3>{{ t('pages.ai_assistant_configured_providers') }}</h3>
          <ProviderListPanel
            :providers="providers"
            :loading="loading"
            :acting-id="actingProviderId"
            @activate="onActivate"
            @test="onTest"
            @edit="openEdit"
            @delete="onDelete"
          />
        </div>
      </el-tab-pane>
    </el-tabs>

    <ProviderConfigDialog
      v-model="dialogVisible"
      :presets="presets"
      :editing="editingProvider"
      :initial-preset="selectedPreset"
      :saving="savingProvider"
      @save="onSaveProvider"
    />

    <GradingReviewDrawer
      v-model="reviewDrawerOpen"
      :task-id="reviewTaskId"
      :next-task-id="nextReviewTaskId"
      @saved="loadTasksOnly(true)"
      @adopted="loadTasksOnly(true)"
      @next="openReviewDrawer"
    />
  </section>
</template>

<style scoped>
.page-heading {
  margin: 0 0 6px;
  font-size: 22px;
}
.desc {
  margin: 0 0 18px;
  font-size: 14px;
  color: var(--tc-text-secondary);
}
.card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 18px;
  margin-bottom: 18px;
}
.card-header-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 12px;
}
.card-header-row h3 {
  margin: 0;
}
</style>
