<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { ElMessageBox } from 'element-plus'
import { Lock, Plus, Refresh } from '@element-plus/icons-vue'
import { securityApi, type AesWhitelistConfig } from '@/api/modules/security'
import { useI18n } from '@/i18n'
import { useFeedbackStore } from '@/stores/feedback'

const { t } = useI18n()
const feedback = useFeedbackStore()

const MAX_PATH_LENGTH = 200
const MAX_PATH_COUNT = 100

const loading = ref(false)
const saving = ref(false)
const errorState = ref<'none' | 'forbidden' | 'error'>('none')
const errorMessage = ref('')
let loadSeq = 0

const serverConfig = ref<AesWhitelistConfig | null>(null)
const whitelistPaths = ref<string[]>([])
const encryptedPaths = ref<string[]>([])
const immutablePaths = ref<string[]>([])
const mandatoryEncryptedPaths = ref<string[]>([])
const enforceRequired = ref(false)

const newWhitelistPath = ref('')
const newEncryptedPath = ref('')

const isEnabled = computed(() => Boolean(serverConfig.value?.enabled))
const immutableSet = computed(() => new Set(immutablePaths.value))
const mandatoryEncryptedSet = computed(() => new Set(mandatoryEncryptedPaths.value))

const isDirty = computed(() => {
  if (!serverConfig.value) return false
  if (enforceRequired.value !== Boolean(serverConfig.value.enforce_required)) return true
  if (whitelistPaths.value.join('\n') !== serverConfig.value.whitelist_paths.join('\n')) return true
  if (encryptedPaths.value.join('\n') !== serverConfig.value.encrypted_paths.join('\n')) return true
  return false
})

function applyConfig(cfg: AesWhitelistConfig) {
  serverConfig.value = {
    enabled: Boolean(cfg.enabled),
    enforce_required: Boolean(cfg.enforce_required),
    whitelist_paths: [...(cfg.whitelist_paths || [])],
    encrypted_paths: [...(cfg.encrypted_paths || [])],
    immutable_whitelist_paths: [...(cfg.immutable_whitelist_paths || [])],
    mandatory_encrypted_paths: [...(cfg.mandatory_encrypted_paths || [])]
  }
  whitelistPaths.value = [...serverConfig.value.whitelist_paths]
  encryptedPaths.value = [...serverConfig.value.encrypted_paths]
  immutablePaths.value = [...(serverConfig.value.immutable_whitelist_paths || [])]
  mandatoryEncryptedPaths.value = [...(serverConfig.value.mandatory_encrypted_paths || [])]
  enforceRequired.value = serverConfig.value.enforce_required
}

async function loadConfig() {
  if (saving.value) return
  const seq = ++loadSeq
  loading.value = true
  errorState.value = 'none'
  errorMessage.value = ''
  try {
    const cfg = await securityApi.getAesWhitelist()
    if (seq !== loadSeq) return
    applyConfig(cfg)
  } catch (err: unknown) {
    if (seq !== loadSeq) return
    const status = (err as { response?: { status?: number } })?.response?.status
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    if (status === 403) {
      errorState.value = 'forbidden'
      errorMessage.value = ''
    } else {
      errorState.value = 'error'
      errorMessage.value = msg || t('securityAes.loadFailed')
    }
  } finally {
    if (seq === loadSeq) loading.value = false
  }
}

function validateAndNormalizePath(raw: string): string | null {
  const trimmed = raw.trim()
  if (!trimmed.startsWith('/') || /\s/.test(trimmed)) {
    feedback.warning(t('securityAes.invalidPath'))
    return null
  }
  if (trimmed.length > MAX_PATH_LENGTH) {
    feedback.warning(t('securityAes.pathTooLong', { max: MAX_PATH_LENGTH }))
    return null
  }
  return trimmed
}

function addWhitelistPath() {
  const path = validateAndNormalizePath(newWhitelistPath.value)
  if (!path) return
  if (whitelistPaths.value.includes(path)) {
    feedback.warning(t('securityAes.duplicatePath'))
    return
  }
  if (whitelistPaths.value.length >= MAX_PATH_COUNT) {
    feedback.warning(t('securityAes.maxPathsExceeded', { max: MAX_PATH_COUNT }))
    return
  }
  whitelistPaths.value = [...whitelistPaths.value, path]
  newWhitelistPath.value = ''
}

function removeWhitelistPath(path: string) {
  if (immutableSet.value.has(path)) return
  whitelistPaths.value = whitelistPaths.value.filter((p) => p !== path)
}

function addEncryptedPath() {
  const path = validateAndNormalizePath(newEncryptedPath.value)
  if (!path) return
  if (encryptedPaths.value.includes(path)) {
    feedback.warning(t('securityAes.duplicatePath'))
    return
  }
  if (encryptedPaths.value.length >= MAX_PATH_COUNT) {
    feedback.warning(t('securityAes.maxPathsExceeded', { max: MAX_PATH_COUNT }))
    return
  }
  encryptedPaths.value = [...encryptedPaths.value, path]
  newEncryptedPath.value = ''
}

function removeEncryptedPath(path: string) {
  if (mandatoryEncryptedSet.value.has(path)) return
  encryptedPaths.value = encryptedPaths.value.filter((p) => p !== path)
}

function onReset() {
  if (serverConfig.value) {
    applyConfig(serverConfig.value)
  }
  newWhitelistPath.value = ''
  newEncryptedPath.value = ''
}

async function onSave() {
  if (saving.value || !serverConfig.value) return
  const turningOnEnforce = enforceRequired.value && !serverConfig.value.enforce_required
  if (turningOnEnforce) {
    try {
      await ElMessageBox.confirm(
        t('securityAes.enforceConfirmBody'),
        t('securityAes.enforceConfirmTitle'),
        { type: 'warning' }
      )
    } catch {
      return
    }
  }

  saving.value = true
  loadSeq += 1
  try {
    const updated = await securityApi.updateAesWhitelist({
      whitelist_paths: whitelistPaths.value,
      encrypted_paths: encryptedPaths.value,
      enforce_required: enforceRequired.value
    })
    applyConfig(updated)
    feedback.success(t('securityAes.savedSuccess'))
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || t('pages.action_failed'))
  } finally {
    saving.value = false
  }
}

onMounted(() => {
  void loadConfig()
})
</script>

<template>
  <section v-if="serverConfig !== null || errorState === 'error'" class="aes-card" aria-labelledby="aes-whitelist-heading">
    <div class="aes-head">
      <div class="aes-title-group">
        <div class="aes-title-row">
          <el-icon class="aes-title-icon"><Lock /></el-icon>
          <h3 id="aes-whitelist-heading">{{ t('securityAes.title') }}</h3>
          <el-tag
            v-if="serverConfig"
            size="small"
            :type="isEnabled ? 'success' : 'info'"
          >
            {{ isEnabled ? t('securityAes.statusEnabled') : t('securityAes.statusDisabled') }}
          </el-tag>
        </div>
        <p class="aes-subtitle">{{ t('securityAes.subtitle') }}</p>
      </div>
      <el-button size="small" :icon="Refresh" :loading="loading" :disabled="saving || loading" @click="loadConfig">
        {{ t('common.refresh') }}
      </el-button>
    </div>

    <el-alert
      v-if="errorState === 'error'"
      type="error"
      :title="errorMessage"
      show-icon
      :closable="false"
      class="aes-alert"
    />

    <div v-else v-loading="loading" class="aes-body">
      <div class="aes-enforce-row">
        <div class="aes-enforce-text">
          <span class="aes-field-label">{{ t('securityAes.enforceLabel') }}</span>
          <span class="aes-field-desc">{{ t('securityAes.enforceDesc') }}</span>
        </div>
        <el-switch v-model="enforceRequired" :disabled="saving" />
      </div>

      <div v-if="immutablePaths.length > 0" class="aes-section">
        <span class="aes-field-label">{{ t('securityAes.immutableWhitelist') }}</span>
        <div class="aes-tag-list">
          <el-tag v-for="p in immutablePaths" :key="p" size="small" type="info" class="aes-mono-tag">
            {{ p }}
          </el-tag>
        </div>
      </div>

      <div class="aes-section">
        <span class="aes-field-label">{{ t('securityAes.whitelistTitle') }}</span>
        <div class="aes-input-row">
          <el-input
            v-model="newWhitelistPath"
            :placeholder="t('securityAes.whitelistPlaceholder')"
            :maxlength="MAX_PATH_LENGTH"
            :disabled="saving"
            @keyup.enter="addWhitelistPath"
          />
          <el-button :icon="Plus" :disabled="saving || !newWhitelistPath.trim()" @click="addWhitelistPath">
            {{ t('securityAes.addPath') }}
          </el-button>
        </div>
        <div v-if="whitelistPaths.length > 0" class="aes-tag-list">
          <el-tag
            v-for="p in whitelistPaths"
            :key="p"
            size="small"
            type="success"
            :closable="!immutableSet.has(p) && !saving"
            class="aes-mono-tag"
            @close="removeWhitelistPath(p)"
          >
            {{ p }}
          </el-tag>
        </div>
        <span v-else class="aes-empty">{{ t('securityAes.whitelistEmpty') }}</span>
      </div>

      <div class="aes-section">
        <span class="aes-field-label">{{ t('securityAes.encryptedTitle') }}</span>
        <div class="aes-input-row">
          <el-input
            v-model="newEncryptedPath"
            :placeholder="t('securityAes.encryptedPlaceholder')"
            :maxlength="MAX_PATH_LENGTH"
            :disabled="saving"
            @keyup.enter="addEncryptedPath"
          />
          <el-button :icon="Plus" :disabled="saving || !newEncryptedPath.trim()" @click="addEncryptedPath">
            {{ t('securityAes.addPath') }}
          </el-button>
        </div>
        <div v-if="encryptedPaths.length > 0" class="aes-tag-list">
          <el-tag
            v-for="p in encryptedPaths"
            :key="p"
            size="small"
            type="primary"
            :closable="!mandatoryEncryptedSet.has(p) && !saving"
            class="aes-mono-tag"
            @close="removeEncryptedPath(p)"
          >
            {{ p }}
          </el-tag>
        </div>
        <span v-else class="aes-empty">{{ t('securityAes.encryptedEmpty') }}</span>
      </div>

      <div class="aes-footer">
        <el-button :disabled="saving || !isDirty" @click="onReset">
          {{ t('securityAes.reset') }}
        </el-button>
        <el-button type="primary" :loading="saving" :disabled="saving || !isDirty" @click="onSave">
          {{ t('securityAes.saveConfig') }}
        </el-button>
      </div>
    </div>
  </section>
</template>

<style scoped>
.aes-card {
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  border-radius: var(--tc-radius-lg);
  padding: 18px 20px;
}
.aes-head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 14px;
}
.aes-title-group {
  display: flex;
  flex-direction: column;
  gap: 4px;
}
.aes-title-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 8px;
}
.aes-title-row h3 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.aes-title-icon {
  color: var(--tc-brand-primary);
}
.aes-subtitle {
  margin: 0;
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.aes-alert {
  margin-top: 8px;
}
.aes-body {
  display: flex;
  flex-direction: column;
  gap: 16px;
}
.aes-enforce-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  padding: 12px 14px;
  border-radius: var(--tc-radius-md);
  background: var(--tc-surface-bg);
  border: 1px solid var(--tc-border-default);
}
.aes-enforce-text {
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.aes-section {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.aes-field-label {
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-primary);
}
.aes-field-desc {
  font-size: 12px;
  color: var(--tc-text-secondary);
}
.aes-input-row {
  display: flex;
  gap: 8px;
}
.aes-tag-list {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
}
.aes-mono-tag {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.aes-empty {
  font-size: 12px;
  color: var(--tc-text-muted);
}
.aes-footer {
  display: flex;
  justify-content: flex-end;
  gap: 8px;
  padding-top: 8px;
  border-top: 1px solid var(--tc-border-default);
}
</style>
