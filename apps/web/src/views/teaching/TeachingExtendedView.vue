<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import axios from 'axios'
import { useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'
import { httpClient, type ApiEnvelope } from '@/api/client/http'
import { coreBusinessApi, type StudentItem } from '@/api/modules/coreBusiness'
import { useI18n } from '@/i18n'
import { useClassroomStore } from '@/stores/classroom'
import HomeworkTabPanel, { type HomeworkItem } from '@/components/business/teaching/HomeworkTabPanel.vue'
import RecitationCheckinTab from '@/components/business/teaching/RecitationCheckinTab.vue'
import ParentCommTabPanel, { type CommItem } from '@/components/business/teaching/ParentCommTabPanel.vue'
import ResourceTabPanel, { type ResourceItem } from '@/components/business/teaching/ResourceTabPanel.vue'

const { t } = useI18n()
const auth = useAuthStore()
const classroom = useClassroomStore()
const activeTab = ref('homework')
const homeworks = ref<HomeworkItem[]>([])
const resources = ref<ResourceItem[]>([])
const comms = ref<CommItem[]>([])
const students = ref<StudentItem[]>([])
const loadingClassData = ref(false)
const loadingResources = ref(false)

let loadSeq = 0
let resourcesLoadSeq = 0
let hwLoadSeq = 0
let commLoadSeq = 0

async function loadResources() {
  const wsId = auth.activeWorkspaceId
  if (!wsId) {
    resources.value = []
    return
  }
  const seq = ++resourcesLoadSeq
  loadingResources.value = true
  try {
    const resR = await httpClient.get<ApiEnvelope<{ items: ResourceItem[] }>>('/resources')
    if (seq !== resourcesLoadSeq || auth.activeWorkspaceId !== wsId) return
    resources.value = resR.data.data.items
  } catch (err: unknown) {
    if (seq === resourcesLoadSeq && !axios.isCancel(err)) useFeedbackStore().error(t('pages.action_failed'))
  } finally {
    if (seq === resourcesLoadSeq) loadingResources.value = false
  }
}

async function loadHomeworksOnly(targetClassId = classroom.activeClassId) {
  if (!targetClassId) return
  const seq = ++hwLoadSeq
  try {
    const hwR = await httpClient.get<ApiEnvelope<{ items: HomeworkItem[] }>>(`/classes/${targetClassId}/homeworks`)
    if (seq !== hwLoadSeq || classroom.activeClassId !== targetClassId) return
    homeworks.value = hwR.data.data.items
  } catch (err: unknown) {
    if (seq === hwLoadSeq && !axios.isCancel(err)) useFeedbackStore().error(t('pages.action_failed'))
  }
}

async function loadCommsOnly(targetClassId = classroom.activeClassId) {
  if (!targetClassId) return
  const seq = ++commLoadSeq
  try {
    const commR = await httpClient.get<ApiEnvelope<{ items: CommItem[] }>>(`/classes/${targetClassId}/communications`)
    if (seq !== commLoadSeq || classroom.activeClassId !== targetClassId) return
    comms.value = commR.data.data.items
  } catch (err: unknown) {
    if (seq === commLoadSeq && !axios.isCancel(err)) useFeedbackStore().error(t('pages.action_failed'))
  }
}

async function loadAll() {
  const seq = ++loadSeq
  const cid = classroom.activeClassId
  if (!cid) {
    homeworks.value = []
    comms.value = []
    students.value = []
    return
  }
  const hSeq = ++hwLoadSeq
  const cSeq = ++commLoadSeq
  loadingClassData.value = true
  try {
    const [hwRes, commRes, stuRes] = await Promise.allSettled([
      httpClient.get<ApiEnvelope<{ items: HomeworkItem[] }>>(`/classes/${cid}/homeworks`),
      httpClient.get<ApiEnvelope<{ items: CommItem[] }>>(`/classes/${cid}/communications`),
      coreBusinessApi.listStudents(cid)
    ])
    if (seq !== loadSeq || classroom.activeClassId !== cid) return
    let nonCancelFailed = 0
    if (hwRes.status === 'fulfilled') {
      if (hSeq === hwLoadSeq) homeworks.value = hwRes.value.data.data.items
    } else if (!axios.isCancel(hwRes.reason)) {
      nonCancelFailed += 1
    }
    if (commRes.status === 'fulfilled') {
      if (cSeq === commLoadSeq) comms.value = commRes.value.data.data.items
    } else if (!axios.isCancel(commRes.reason)) {
      nonCancelFailed += 1
    }
    if (stuRes.status === 'fulfilled') {
      students.value = stuRes.value
    } else if (!axios.isCancel(stuRes.reason)) {
      nonCancelFailed += 1
    }
    if (nonCancelFailed > 0) {
      useFeedbackStore().error(t('pages.action_failed'))
    }
  } finally {
    if (seq === loadSeq) loadingClassData.value = false
  }
}

watch(
  () => auth.activeWorkspaceId,
  (wsId) => {
    resourcesLoadSeq += 1
    if (wsId) {
      void loadResources()
    } else {
      resources.value = []
    }
  }
)

watch(
  () => classroom.activeClassId,
  (id) => {
    loadSeq += 1
    hwLoadSeq += 1
    commLoadSeq += 1
    homeworks.value = []
    comms.value = []
    students.value = []
    if (id) void loadAll()
  },
  { immediate: true }
)

onMounted(async () => {
  void loadResources()
  await classroom.fetchClasses()
})
</script>

<template>
  <section class="w10-page" aria-labelledby="ext-title">
    <header class="w10-header">
      <h1 id="ext-title" class="page-heading">{{ t('pages.teaching_extende_homework_resources_parents') }}</h1>
    </header>

    <el-tabs v-model="activeTab">
      <el-tab-pane :label="t('pages.teaching_extende_homework')" name="homework">
        <div v-loading="loadingClassData">
          <HomeworkTabPanel
            :class-id="classroom.activeClassId"
            :homeworks="homeworks"
            :students="students"
            @refresh="loadHomeworksOnly()"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane :label="t('recitation.tabTitle')" name="recitation" lazy>
        <RecitationCheckinTab :class-id="classroom.activeClassId" :students="students" />
      </el-tab-pane>

      <el-tab-pane :label="t('pages.teaching_extende_parent_comms')" name="communication">
        <div v-loading="loadingClassData">
          <ParentCommTabPanel
            :class-id="classroom.activeClassId"
            :comms="comms"
            :students="students"
            @refresh="loadCommsOnly()"
          />
        </div>
      </el-tab-pane>

      <el-tab-pane :label="t('pages.teaching_extende_resources')" name="resources">
        <div v-loading="loadingResources">
          <ResourceTabPanel
            :class-id="classroom.activeClassId"
            :resources="resources"
            @refresh="loadResources()"
          />
        </div>
      </el-tab-pane>
    </el-tabs>
  </section>
</template>

<style scoped>
.w10-page {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.page-heading {
  margin: 0;
  font-size: 24px;
  font-weight: 600;
  letter-spacing: -0.2px;
}
</style>
