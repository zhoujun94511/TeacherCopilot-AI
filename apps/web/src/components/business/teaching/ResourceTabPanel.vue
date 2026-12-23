<script setup lang="ts">
import { computed, reactive, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { CopyDocument, Delete, Download, EditPen, Plus, Search, Upload, View } from '@element-plus/icons-vue'
import { httpClient } from '@/api/client/http'
import { downloadAuthenticatedFile, extractBlobErrorMessage } from '@/utils/fileDownload'
import { localizeResourceCategory } from '@/utils/displayLabels'
import { renderSafeMarkdown } from '@/utils/markdown'
import { useFeedbackStore } from '@/stores/feedback'
import { useI18n } from '@/i18n'

export interface ResourceItem {
  id: string
  class_id?: string | null
  category: string
  title: string
  tags: string[]
  file_name?: string | null
  mime_type?: string | null
  has_content?: boolean
  created_at?: string | null
  updated_at?: string | null
}

const props = defineProps<{
  classId: string
  resources: ResourceItem[]
}>()

const emit = defineEmits<{
  (e: 'refresh'): void
}>()

const { t, isEnglish } = useI18n()
const feedback = useFeedbackStore()

const RESOURCE_CATEGORIES: Array<[string, string]> = [
  ['教案', 'Lesson Plan'],
  ['课件', 'Slides'],
  ['试卷', 'Exam Paper'],
  ['习题', 'Exercises'],
  ['班会材料', 'Homeroom'],
  ['其他', 'Other']
]

const DEFAULT_RESOURCE_CATEGORY = RESOURCE_CATEGORIES[0][0]
const MAX_IMPORT_BYTES = 500 * 1024

const categoryFilter = ref('')
const keyword = ref('')

const editorOpen = ref(false)
const editingId = ref<string | null>(null)
const savingResource = ref(false)
const loadingEditContent = ref(false)
const deletingId = ref<string | null>(null)
const fileInputRef = ref<HTMLInputElement | null>(null)

const resForm = reactive({
  category: DEFAULT_RESOURCE_CATEGORY,
  title: '',
  tagsInput: '',
  content: '',
  fileName: ''
})

const previewOpen = ref(false)
const previewItem = ref<ResourceItem | null>(null)
const previewContent = ref('')
const previewLoading = ref(false)
let previewSeq = 0

const filteredResources = computed(() => {
  const cat = categoryFilter.value.trim()
  const q = keyword.value.trim().toLowerCase()
  return props.resources.filter((item) => {
    if (cat && item.category !== cat) return false
    if (!q) return true
    const inTitle = (item.title || '').toLowerCase().includes(q)
    const inCategory = (item.category || '').toLowerCase().includes(q)
    const inTags = (item.tags || []).some((tag) => tag.toLowerCase().includes(q))
    return inTitle || inCategory || inTags
  })
})

const renderedPreviewHtml = computed(() => renderSafeMarkdown(previewContent.value))

function formatTimestamp(ts?: string | null): string {
  if (!ts) return '—'
  return ts.replace('T', ' ').slice(0, 16)
}

function parseTags(raw: string): string[] {
  return raw
    .split(/[,，、\s]+/)
    .map((s) => s.trim())
    .filter(Boolean)
    .slice(0, 10)
}

async function fetchResourceText(resourceId: string): Promise<string> {
  const resp = await httpClient.get<string>(`/resources/${resourceId}/content`, {
    responseType: 'text'
  })
  return typeof resp.data === 'string' ? resp.data : String(resp.data ?? '')
}

function openCreateDialog() {
  editingId.value = null
  resForm.category = DEFAULT_RESOURCE_CATEGORY
  resForm.title = ''
  resForm.tagsInput = ''
  resForm.content = ''
  resForm.fileName = ''
  loadingEditContent.value = false
  editorOpen.value = true
}

async function openEditDialog(row: ResourceItem) {
  editingId.value = row.id
  resForm.category = row.category || DEFAULT_RESOURCE_CATEGORY
  resForm.title = row.title || ''
  resForm.tagsInput = (row.tags || []).join(', ')
  resForm.content = ''
  resForm.fileName = row.file_name || ''
  editorOpen.value = true
  if (row.has_content) {
    loadingEditContent.value = true
    try {
      const text = await fetchResourceText(row.id)
      if (editingId.value === row.id) {
        resForm.content = text
      }
    } catch {
      feedback.warning(t('ux.resourceLoadContentFailed'))
    } finally {
      loadingEditContent.value = false
    }
  }
}

async function openPreview(row: ResourceItem) {
  previewItem.value = row
  previewContent.value = ''
  previewOpen.value = true
  const seq = ++previewSeq
  if (!row.has_content) {
    previewLoading.value = false
    return
  }
  previewLoading.value = true
  try {
    const text = await fetchResourceText(row.id)
    if (seq !== previewSeq) return
    previewContent.value = text
  } catch {
    if (seq === previewSeq) feedback.error(t('ux.resourceLoadContentFailed'))
  } finally {
    if (seq === previewSeq) previewLoading.value = false
  }
}

function triggerLocalImport() {
  fileInputRef.value?.click()
}

async function onLocalFilePicked(ev: Event) {
  const input = ev.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file) return
  if (file.size > MAX_IMPORT_BYTES) {
    feedback.warning(t('ux.resourceImportTooLarge'))
    return
  }
  try {
    const text = await file.text()
    resForm.content = text
    resForm.fileName = file.name
    if (!resForm.title.trim()) {
      resForm.title = file.name.replace(/\.(md|markdown|txt)$/i, '').slice(0, 60)
    }
    feedback.success(t('ux.resourceImportSuccess', { name: file.name }))
  } catch {
    feedback.error(t('pages.action_failed'))
  }
}

async function onSaveResource() {
  if (savingResource.value) return
  if (!resForm.title.trim()) {
    feedback.warning(t('pages.teaching_extende_enter_resource_title'))
    return
  }
  savingResource.value = true
  try {
    const payload: Record<string, unknown> = {
      category: resForm.category.trim() || DEFAULT_RESOURCE_CATEGORY,
      title: resForm.title.trim(),
      tags: parseTags(resForm.tagsInput),
      file_name: resForm.fileName.trim() || null
    }
    if (resForm.content.trim()) {
      payload.content = resForm.content
    }
    if (editingId.value) {
      await httpClient.patch(`/resources/${editingId.value}`, payload)
      feedback.success(t('ux.resourceUpdated'))
      if (previewOpen.value && previewItem.value?.id === editingId.value) {
        previewItem.value = {
          ...previewItem.value,
          category: String(payload.category),
          title: String(payload.title),
          tags: payload.tags as string[],
          has_content: previewItem.value.has_content || Boolean(payload.content)
        }
        if (payload.content) previewContent.value = String(payload.content)
      }
    } else {
      payload.class_id = props.classId || null
      await httpClient.post('/resources', payload)
      feedback.success(t('pages.teaching_extende_resource_saved'))
    }
    editorOpen.value = false
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    savingResource.value = false
  }
}

async function onDeleteResource(row: ResourceItem) {
  if (deletingId.value) return
  try {
    await ElMessageBox.confirm(
      t('ux.resourceDeleteConfirmBody', { title: row.title }),
      t('ux.resourceDeleteConfirmTitle'),
      {
        type: 'warning',
        confirmButtonText: t('common.confirm'),
        cancelButtonText: t('common.cancel')
      }
    )
  } catch {
    return
  }
  deletingId.value = row.id
  try {
    await httpClient.delete(`/resources/${row.id}`)
    feedback.success(t('ux.resourceDeleted'))
    if (previewOpen.value && previewItem.value?.id === row.id) {
      previewOpen.value = false
      previewItem.value = null
      previewContent.value = ''
    }
    emit('refresh')
  } catch (err) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    deletingId.value = null
  }
}

async function onDownloadResource(row: ResourceItem) {
  try {
    await downloadAuthenticatedFile(`/resources/${row.id}/content`, {
      fallbackFilename: row.file_name || `${row.title}.md`
    })
  } catch (err) {
    const msg = await extractBlobErrorMessage(err, t('pages.export_failed'))
    feedback.error(msg)
  }
}

async function copyPreviewContent() {
  if (!previewContent.value) return
  try {
    await navigator.clipboard.writeText(previewContent.value)
    feedback.success(t('aligned.copied'))
  } catch {
    feedback.warning(t('aligned.copyFailed'))
  }
}
</script>

<template>
  <div>
    <div class="toolbar-card">
      <div class="toolbar-left">
        <el-select
          v-model="categoryFilter"
          clearable
          :placeholder="t('ux.resourceAllCategories')"
          style="width: 145px"
        >
          <el-option value="" :label="t('ux.resourceAllCategories')" />
          <el-option v-for="[zh, en] in RESOURCE_CATEGORIES" :key="zh" :label="isEnglish ? en : zh" :value="zh" />
        </el-select>
        <el-input
          v-model="keyword"
          clearable
          :prefix-icon="Search"
          :placeholder="t('ux.resourceSearchPlaceholder')"
          style="width: 240px"
        />
        <span class="count-summary tc-num">
          {{ t('ux.resourceCountSummary', { count: filteredResources.length }) }}
        </span>
      </div>
      <el-button type="primary" :icon="Plus" @click="openCreateDialog">
        {{ t('ux.resourceCreateBtn') }}
      </el-button>
    </div>

    <div class="table-card">
      <el-table :data="filteredResources" :empty-text="t('ux.resourceEmptyList')">
        <el-table-column :label="t('pages.teaching_extende_category_2')" width="115">
          <template #default="{ row }">
            <el-tag size="small" type="info">{{ localizeResourceCategory(row.category) }}</el-tag>
          </template>
        </el-table-column>

        <el-table-column :label="t('pages.teaching_extende_title_2')" min-width="220">
          <template #default="{ row }">
            <button type="button" class="title-link" @click="openPreview(row)">
              {{ row.title }}
            </button>
          </template>
        </el-table-column>

        <el-table-column :label="t('aligned.resourceTagsLabel')" min-width="150">
          <template #default="{ row }">
            <div v-if="row.tags && row.tags.length > 0" class="tag-list">
              <el-tag v-for="tag in row.tags" :key="tag" size="small" effect="plain">{{ tag }}</el-tag>
            </div>
            <span v-else class="muted-text">—</span>
          </template>
        </el-table-column>

        <el-table-column :label="t('ux.resourceStatusCol')" width="110">
          <template #default="{ row }">
            <el-tag size="small" :type="row.has_content ? 'success' : 'info'" effect="light">
              {{ row.has_content ? t('ux.resourceHasContent') : t('ux.resourceMetaOnly') }}
            </el-tag>
          </template>
        </el-table-column>

        <el-table-column :label="t('ux.resourceCreatedAt')" width="155">
          <template #default="{ row }">
            <span class="time-mono tc-num">{{ formatTimestamp(row.created_at) }}</span>
          </template>
        </el-table-column>

        <el-table-column :label="t('pages.grading_studio_actions')" width="220" align="right">
          <template #default="{ row }">
            <div class="row-actions">
              <el-button link type="primary" :icon="View" @click="openPreview(row)">
                {{ t('ux.resourceView') }}
              </el-button>
              <el-button link type="primary" :icon="EditPen" @click="openEditDialog(row)">
                {{ t('ux.resourceEdit') }}
              </el-button>
              <el-button v-if="row.has_content" link type="primary" :icon="Download" @click="onDownloadResource(row)">
                {{ t('pages.resource_download') }}
              </el-button>
              <el-button
                link
                type="danger"
                :icon="Delete"
                :loading="deletingId === row.id"
                @click="onDeleteResource(row)"
              >
                {{ t('ux.resourceDelete') }}
              </el-button>
            </div>
          </template>
        </el-table-column>
      </el-table>
    </div>

    <!-- Create / Edit Dialog -->
    <el-dialog
      v-model="editorOpen"
      :title="editingId ? t('ux.resourceEditTitle') : t('ux.resourceCreateTitle')"
      width="620px"
      destroy-on-close
    >
      <el-form label-position="top" v-loading="loadingEditContent">
        <div class="dialog-row-2">
          <el-form-item :label="t('ux.resourceCategoryLabel')" style="width: 170px">
            <el-select v-model="resForm.category" filterable allow-create style="width: 100%">
              <el-option v-for="[zh, en] in RESOURCE_CATEGORIES" :key="zh" :label="isEnglish ? en : zh" :value="zh" />
            </el-select>
          </el-form-item>
          <el-form-item :label="t('ux.resourceTitleLabel')" style="flex: 1">
            <el-input v-model="resForm.title" :placeholder="t('pages.teaching_extende_resource_title')" />
          </el-form-item>
        </div>

        <el-form-item :label="t('ux.resourceTagsLabel')">
          <el-input v-model="resForm.tagsInput" :placeholder="t('aligned.resourceTagsPlaceholder')" />
        </el-form-item>

        <el-form-item>
          <template #label>
            <div class="content-label-row">
              <span>{{ t('ux.resourceContentLabel') }}</span>
              <input
                ref="fileInputRef"
                type="file"
                accept=".md,.markdown,.txt,text/markdown,text/plain"
                class="hidden-file-input"
                @change="onLocalFilePicked"
              />
              <el-button size="small" plain :icon="Upload" @click="triggerLocalImport">
                {{ t('ux.resourceImportLocalFile') }}
              </el-button>
            </div>
          </template>
          <el-input
            v-model="resForm.content"
            type="textarea"
            :rows="8"
            :placeholder="t('homework.resourceContentPlaceholder')"
          />
        </el-form-item>
      </el-form>

      <template #footer>
        <el-button @click="editorOpen = false">{{ t('common.cancel') }}</el-button>
        <el-button type="primary" :loading="savingResource" @click="onSaveResource">
          {{ t('common.confirm') }}
        </el-button>
      </template>
    </el-dialog>

    <!-- Preview Drawer -->
    <el-drawer
      v-model="previewOpen"
      :title="previewItem?.title || t('ux.resourcePreviewTitle')"
      size="580px"
    >
      <div v-if="previewItem" class="preview-shell" v-loading="previewLoading">
        <div class="preview-meta">
          <el-tag size="small" type="info">{{ localizeResourceCategory(previewItem.category) }}</el-tag>
          <el-tag v-for="tag in previewItem.tags" :key="tag" size="small" effect="plain">{{ tag }}</el-tag>
          <span class="time-mono tc-num">{{ formatTimestamp(previewItem.created_at) }}</span>
        </div>

        <div class="preview-actions">
          <el-button size="small" plain :icon="EditPen" @click="openEditDialog(previewItem)">
            {{ t('ux.resourceEdit') }}
          </el-button>
          <el-button
            v-if="previewContent"
            size="small"
            plain
            :icon="CopyDocument"
            @click="copyPreviewContent"
          >
            {{ t('ux.resourceCopyContent') }}
          </el-button>
          <el-button
            v-if="previewItem.has_content"
            size="small"
            type="primary"
            plain
            :icon="Download"
            @click="onDownloadResource(previewItem)"
          >
            {{ t('pages.resource_download') }}
          </el-button>
          <el-button
            size="small"
            type="danger"
            plain
            :icon="Delete"
            :loading="deletingId === previewItem.id"
            @click="onDeleteResource(previewItem)"
          >
            {{ t('ux.resourceDelete') }}
          </el-button>
        </div>

        <div v-if="previewContent" class="preview-body tc-md" v-html="renderedPreviewHtml" />
        <el-empty v-else-if="!previewLoading" :description="t('ux.resourceEmptyContent')" :image-size="64">
          <el-button type="primary" plain size="small" @click="openEditDialog(previewItem)">
            {{ t('ux.resourceEdit') }}
          </el-button>
        </el-empty>
      </div>
    </el-drawer>
  </div>
</template>

<style scoped>
.toolbar-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 12px 16px;
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}
.toolbar-left {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
}
.count-summary {
  font-size: 12px;
  color: var(--tc-text-muted);
}
.table-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  overflow: hidden;
}
.title-link {
  border: none;
  background: transparent;
  padding: 0;
  text-align: left;
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-brand-primary);
  cursor: pointer;
}
.title-link:hover {
  text-decoration: underline;
}
.tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.row-actions {
  display: inline-flex;
  align-items: center;
  justify-content: flex-end;
  gap: 4px;
  flex-wrap: wrap;
}
.time-mono {
  font-family: var(--tc-font-mono);
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.muted-text {
  color: var(--tc-text-muted);
}
.dialog-row-2 {
  display: flex;
  gap: 12px;
  flex-wrap: wrap;
}
.content-label-row {
  width: 100%;
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.hidden-file-input {
  display: none;
}
.preview-shell {
  display: flex;
  flex-direction: column;
  gap: 14px;
}
.preview-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
}
.preview-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  padding-bottom: 12px;
  border-bottom: 1px solid var(--tc-border-default);
}
.preview-body {
  font-size: 14px;
  line-height: 1.7;
  color: var(--tc-text-primary);
  word-break: break-word;
}
</style>
