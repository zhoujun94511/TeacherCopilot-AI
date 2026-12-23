<script setup lang="ts">
import { reactive, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Checked, Cpu, DataAnalysis, Lock, User } from '@element-plus/icons-vue'
import QrLoginPanel from '@/components/auth/QrLoginPanel.vue'
import LocaleSwitch from '@/components/common/LocaleSwitch.vue'
import type { AuthTokenData } from '@/api/modules/auth'
import { useI18n } from '@/i18n'
import { useAuthStore } from '@/stores/auth'
import { useFeedbackStore } from '@/stores/feedback'

const router = useRouter()
const auth = useAuthStore()
const feedback = useFeedbackStore()
const { locale, t } = useI18n()

const loginMode = ref<'password' | 'qr'>('password')
const loading = ref(false)
const form = reactive({
  usernameOrEmail: '',
  password: ''
})

async function onQrAuthenticated(tokenPair: AuthTokenData) {
  auth.applyTokenData(tokenPair)
  feedback.success(t('auth.qrSuccess'))
  await router.push('/dashboard')
}

async function onSubmit() {
  if (loading.value) return
  if (!form.usernameOrEmail || !form.password) {
    feedback.warning(locale.value === 'en-US' ? 'Please enter username and password' : '请输入账号与密码')
    return
  }
  loading.value = true
  try {
    await auth.login(form.usernameOrEmail, form.password)
    feedback.success(locale.value === 'en-US' ? 'Signed in' : '登录成功')
    await router.push('/dashboard')
  } catch (err: unknown) {
    const msg = (err as { response?: { data?: { message?: string } } })?.response?.data?.message
    feedback.error(msg || (locale.value === 'en-US' ? 'Sign in failed' : '登录失败，请检查账号密码或网络连接'))
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <main class="login-canvas">
    <div class="login-frame">
      <aside class="brand-pane" aria-label="TeacherCopilot">
        <div class="brand-top">
          <img src="/logo.png" alt="TeacherCopilot" class="brand-mark" />
          <span class="brand-wordmark">TeacherCopilot</span>
        </div>

        <h2 class="brand-headline">
          <template v-if="locale === 'en-US'">Automate the routine,<br />focus on every student.</template>
          <template v-else>把繁琐教务交给系统，<br />把专注留给每一位学生。</template>
        </h2>

        <figure class="hero-frame">
          <img src="/illustrations/login-hero.jpg" alt="TeacherCopilot" class="hero-img" />
        </figure>

        <div class="feature-pills">
          <span class="feature-pill">
            <el-icon><Checked /></el-icon>
            {{ locale === 'en-US' ? 'Roll Call' : '离线点名' }}
          </span>
          <span class="feature-pill">
            <el-icon><Cpu /></el-icon>
            {{ locale === 'en-US' ? 'AI Grading' : 'AI 批改' }}
          </span>
          <span class="feature-pill">
            <el-icon><DataAnalysis /></el-icon>
            {{ locale === 'en-US' ? '360° Profile' : '成长画像' }}
          </span>
        </div>
      </aside>

      <section class="form-pane" aria-labelledby="login-heading">
        <div class="form-topbar">
          <LocaleSwitch />
        </div>

        <div class="form-body">
          <div class="form-brand">
            <img src="/logo.png" alt="TeacherCopilot" class="form-logo mobile-only-logo" />
            <h1 id="login-heading">
              {{ loginMode === 'qr' ? t('auth.qrHeading') : (locale === 'en-US' ? 'Sign In' : '账号登录') }}
            </h1>
          </div>

          <div class="login-mode-tabs" role="tablist">
            <button
              type="button"
              role="tab"
              :aria-selected="loginMode === 'password'"
              class="mode-tab"
              :class="{ active: loginMode === 'password' }"
              @click="loginMode = 'password'"
            >
              {{ t('auth.passwordTab') }}
            </button>
            <button
              type="button"
              role="tab"
              :aria-selected="loginMode === 'qr'"
              class="mode-tab"
              :class="{ active: loginMode === 'qr' }"
              @click="loginMode = 'qr'"
            >
              {{ t('auth.qrTab') }}
            </button>
          </div>

          <QrLoginPanel v-if="loginMode === 'qr'" @authenticated="onQrAuthenticated" />

          <el-form v-else label-position="top" size="large" @submit.prevent="onSubmit">
            <el-form-item :label="locale === 'en-US' ? 'Username or Email' : '用户名或邮箱'">
              <el-input
                v-model="form.usernameOrEmail"
                :prefix-icon="User"
                autocomplete="username"
                :placeholder="locale === 'en-US' ? 'Enter username or email' : '请输入用户名或邮箱'"
              />
            </el-form-item>
            <el-form-item :label="locale === 'en-US' ? 'Password' : '密码'">
              <el-input
                v-model="form.password"
                :prefix-icon="Lock"
                type="password"
                show-password
                autocomplete="current-password"
                :placeholder="locale === 'en-US' ? 'Enter password' : '请输入密码'"
              />
            </el-form-item>
            <el-button type="primary" native-type="submit" :loading="loading" class="submit-btn">
              {{ locale === 'en-US' ? 'Sign In' : '登录工作台' }}
            </el-button>
          </el-form>
        </div>
      </section>
    </div>
  </main>
</template>

<style scoped>
.login-canvas {
  min-height: 100vh;
  min-height: 100dvh;
  display: grid;
  place-items: center;
  padding: max(24px, env(safe-area-inset-top, 24px)) 24px max(24px, env(safe-area-inset-bottom, 24px));
  background:
    radial-gradient(circle at 18% 20%, rgba(22, 93, 255, 0.1), transparent 42%),
    radial-gradient(circle at 82% 82%, rgba(16, 185, 129, 0.08), transparent 42%),
    var(--tc-surface-bg);
}

.login-frame {
  width: 100%;
  max-width: 920px;
  height: 540px;
  display: grid;
  grid-template-columns: 46% 54%;
  border-radius: 24px;
  overflow: hidden;
  background: var(--tc-surface-card);
  border: 1px solid var(--tc-border-default);
  box-shadow: 0 24px 64px rgba(15, 23, 42, 0.12);
}

.brand-pane {
  position: relative;
  padding: 36px 34px;
  background: linear-gradient(155deg, #0d2149 0%, #14377a 55%, #165dff 100%);
  color: #f8fafc;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 20px;
}

.brand-pane::before {
  content: '';
  position: absolute;
  inset: 0;
  background-image: radial-gradient(rgba(255, 255, 255, 0.09) 1px, transparent 1px);
  background-size: 20px 20px;
  pointer-events: none;
}

.brand-top,
.brand-headline,
.hero-frame,
.feature-pills {
  position: relative;
}

.brand-top {
  display: flex;
  align-items: center;
  gap: 10px;
}

.brand-mark {
  width: 34px;
  height: 34px;
  background: transparent;
  padding: 0;
  object-fit: contain;
}

.brand-wordmark {
  font-size: 16px;
  font-weight: 700;
  letter-spacing: -0.01em;
}

.brand-headline {
  margin: 0;
  font-size: 24px;
  line-height: 1.35;
  min-height: 66px;
  font-weight: 700;
  letter-spacing: -0.02em;
}

.hero-frame {
  margin: 0;
  border-radius: 14px;
  overflow: hidden;
  border: 1px solid rgba(255, 255, 255, 0.22);
  box-shadow: 0 14px 32px rgba(7, 20, 48, 0.3);
}

.hero-img {
  display: block;
  width: 100%;
  aspect-ratio: 16 / 9;
  object-fit: cover;
}

.feature-pills {
  display: flex;
  flex-wrap: nowrap;
  gap: 8px;
}

.feature-pill {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  padding: 6px 11px;
  border-radius: 999px;
  background: rgba(255, 255, 255, 0.13);
  border: 1px solid rgba(255, 255, 255, 0.18);
  font-size: 12px;
  font-weight: 500;
  color: #f8fafc;
  white-space: nowrap;
}

.form-pane {
  padding: 24px 44px 40px;
  display: flex;
  flex-direction: column;
}

.form-topbar {
  display: flex;
  justify-content: flex-end;
  margin-bottom: 12px;
}

.form-body {
  flex: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  max-width: 360px;
  width: 100%;
  margin: 0 auto;
}

.form-brand {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 10px;
  margin-bottom: 18px;
  text-align: center;
}

.login-mode-tabs {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 4px;
  padding: 4px;
  margin-bottom: 20px;
  border-radius: 10px;
  background: var(--tc-surface-subtle, rgba(15, 23, 42, 0.05));
  border: 1px solid var(--tc-border-default);
}

.mode-tab {
  border: none;
  background: transparent;
  padding: 8px 12px;
  border-radius: 8px;
  font-size: 13px;
  font-weight: 600;
  color: var(--tc-text-secondary);
  cursor: pointer;
  transition: background-color 0.16s ease, color 0.16s ease, box-shadow 0.16s ease;
}

.mode-tab.active {
  background: var(--tc-surface-card);
  color: var(--el-color-primary, #165dff);
  box-shadow: 0 2px 6px rgba(15, 23, 42, 0.08);
}

.form-logo {
  width: 36px;
  height: 36px;
  object-fit: contain;
  flex-shrink: 0;
}

.mobile-only-logo {
  display: none;
}

.form-brand h1 {
  margin: 0;
  font-size: 24px;
  font-weight: 700;
  letter-spacing: -0.02em;
  color: var(--tc-text-primary);
}

.submit-btn {
  width: 100%;
  margin-top: 8px;
  height: 44px;
  font-weight: 600;
  border-radius: 10px;
}

@media (max-width: 820px) {
  .login-frame {
    grid-template-columns: 1fr;
    max-width: 420px;
    height: auto;
  }
  .brand-pane {
    display: none;
  }
  .mobile-only-logo {
    display: block;
  }
  .form-pane {
    padding: 24px 28px 34px;
  }
}
</style>
