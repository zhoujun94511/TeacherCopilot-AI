<script setup lang="ts">
import { onMounted, ref, watch } from 'vue'
import { useRoute } from 'vue-router'
import axios from 'axios'
import { useI18n } from '@/i18n'
import { localizeSubject } from '@/utils/displayLabels'

interface ReportExam {
  title: string
  subject: string
  score: number
  full_score: number
  exam_date: string | null
}

interface ReportData {
  student_name: string
  class_name: string
  total_points: number
  attendance: { present: number; late: number; absent: number; leave: number; early_leave?: number }
  average_score: number | null
  exams: ReportExam[]
  teacher_note: string
  teacher_name: string
  generated_at: string
}

const route = useRoute()
const { t } = useI18n()

const loading = ref(true)
const needPasscode = ref(false)
const passcode = ref('')
const errorMsg = ref('')
const report = ref<ReportData | null>(null)
const expiresAt = ref('')
let reqSeq = 0

async function loadReport(code?: string) {
  const token = String(route.params.token || '')
  if (!token) {
    reqSeq += 1
    loading.value = false
    report.value = null
    needPasscode.value = false
    errorMsg.value = t('pages.report_card_expired_or_missing')
    return
  }
  if (needPasscode.value && !(code || '').trim()) {
    errorMsg.value = t('pages.report_card_passcode_placeholder')
    return
  }
  const seq = ++reqSeq
  loading.value = true
  errorMsg.value = ''
  try {
    const base = (import.meta.env.VITE_API_BASE_URL as string | undefined) || '/api/v1'
    const cleanCode = (code || '').trim()
    const localeHeader = localStorage.getItem('tc_locale') || 'zh-CN'
    // M1: Send passcode via POST JSON body so it never leaks into URL query strings or access logs
    const res = await axios.post(
      `${base.replace(/\/$/, '')}/public/report-cards/${encodeURIComponent(token)}`,
      cleanCode ? { passcode: cleanCode } : {},
      {
        timeout: 15000,
        headers: { 'Accept-Language': localeHeader }
      }
    )
    if (seq !== reqSeq || String(route.params.token || '') !== token) return
    report.value = res.data.data.report
    expiresAt.value = res.data.data.expires_at || ''
    needPasscode.value = false
  } catch (err: unknown) {
    if (seq !== reqSeq || String(route.params.token || '') !== token) return
    const resp = (err as { response?: { status?: number; data?: { code?: string; message?: string } } })?.response
    const codeStr = resp?.data?.code
    if (codeStr === 'PASSCODE_REQUIRED' || codeStr === 'PASSCODE_INVALID') {
      needPasscode.value = true
      if (codeStr === 'PASSCODE_INVALID') {
        errorMsg.value = t('pages.report_card_wrong_passcode')
      }
    } else {
      errorMsg.value = resp?.data?.message || t('pages.report_card_expired_or_missing')
    }
  } finally {
    if (seq === reqSeq) loading.value = false
  }
}

function onPrintCard() {
  window.print()
}

watch(
  () => route.params.token,
  () => {
    reqSeq += 1
    report.value = null
    expiresAt.value = ''
    passcode.value = ''
    needPasscode.value = false
    errorMsg.value = ''
    void loadReport()
  }
)

onMounted(() => {
  void loadReport()
})
</script>

<template>
  <div class="rc-page">
    <div v-if="loading" class="rc-shell rc-center">
      <el-skeleton :rows="6" animated />
    </div>

    <div v-else-if="needPasscode" class="rc-shell rc-gate">
      <h2>{{ t('pages.report_card_passcode_title') }}</h2>
      <p class="rc-sub">{{ t('pages.report_card_passcode_hint') }}</p>
      <el-input
        v-model="passcode"
        show-password
        :placeholder="t('pages.report_card_passcode_placeholder')"
        @keyup.enter="loadReport(passcode)"
      />
      <p v-if="errorMsg" class="rc-err">{{ errorMsg }}</p>
      <el-button type="primary" style="width: 100%; margin-top: 12px" @click="loadReport(passcode)">
        {{ t('pages.report_card_unlock') }}
      </el-button>
    </div>

    <div v-else-if="errorMsg || !report" class="rc-shell rc-center">
      <el-empty :description="errorMsg || t('pages.report_card_expired_or_missing')" />
    </div>

    <article v-else class="rc-shell rc-card">
      <header class="rc-hero">
        <div>
          <span class="rc-badge">{{ t('brand.subtitle') }}</span>
          <h1>{{ report.student_name }} · {{ t('pages.report_card_title') }}</h1>
          <p class="rc-hero-meta">{{ report.class_name }} · {{ report.teacher_name }}</p>
        </div>
        <el-button class="no-print" size="small" @click="onPrintCard">
          {{ t('pages.report_card_print') }}
        </el-button>
      </header>

      <section class="rc-kpis">
        <div class="rc-kpi">
          <strong>{{ report.total_points }}</strong>
          <span>{{ t('pages.student_profile_active_points') }}</span>
        </div>
        <div class="rc-kpi">
          <strong>{{ report.average_score !== null ? report.average_score : '—' }}</strong>
          <span>{{ t('pages.report_card_avg_score') }}</span>
        </div>
        <div class="rc-kpi">
          <strong>{{ report.attendance.present }} / {{ report.attendance.late }}</strong>
          <span>{{ t('pages.report_card_att_summary') }}</span>
        </div>
      </section>

      <section class="rc-att-strip">
        <div class="rc-att-chip"><span>{{ t('pages.student_profile_present') }}</span><strong class="tc-num">{{ report.attendance.present }}</strong></div>
        <div class="rc-att-chip"><span>{{ t('pages.student_profile_late') }}</span><strong class="tc-num">{{ report.attendance.late }}</strong></div>
        <div class="rc-att-chip"><span>{{ t('pages.student_profile_early') }}</span><strong class="tc-num">{{ report.attendance.early_leave ?? 0 }}</strong></div>
        <div class="rc-att-chip"><span>{{ t('pages.student_profile_leave') }}</span><strong class="tc-num">{{ report.attendance.leave }}</strong></div>
        <div class="rc-att-chip"><span>{{ t('pages.student_profile_absent') }}</span><strong class="tc-num">{{ report.attendance.absent }}</strong></div>
      </section>

      <section class="rc-section">
        <h3>{{ t('pages.report_card_recent_exams') }}</h3>
        <div v-if="report.exams.length === 0" class="rc-sub">{{ t('pages.student_profile_no_exam_scores_yet') }}</div>
        <div v-else class="rc-exam-list">
          <div v-for="(ex, idx) in report.exams" :key="idx" class="rc-exam-row">
            <div>
              <strong>{{ ex.title }}</strong>
              <span class="rc-sub"> · {{ localizeSubject(ex.subject) }}</span>
            </div>
            <strong class="rc-score">{{ ex.score }} / {{ ex.full_score }}</strong>
          </div>
        </div>
      </section>

      <section class="rc-note">
        <h3>{{ t('pages.report_card_teacher_note') }}</h3>
        <p>{{ report.teacher_note || t('pages.report_card_default_note') }}</p>
      </section>

      <footer class="rc-foot">
        <span>{{ t('pages.report_card_valid_until') }} {{ expiresAt.slice(0, 16).replace('T', ' ') }}</span>
      </footer>
    </article>
  </div>
</template>

<style scoped>
.rc-page {
  min-height: 100vh;
  background: #f1f5f9;
  padding: 28px 16px;
  display: flex;
  justify-content: center;
  align-items: flex-start;
}
.rc-shell {
  width: 100%;
  max-width: 620px;
  background: #ffffff;
  border-radius: 16px;
  box-shadow: 0 12px 32px rgba(15, 23, 42, 0.08);
  overflow: hidden;
}
.rc-center,
.rc-gate {
  padding: 32px 24px;
}
.rc-gate h2 {
  margin: 0 0 8px;
  font-size: 18px;
}
.rc-err {
  color: #dc2626;
  font-size: 13px;
  margin-top: 8px;
}
.rc-hero {
  background: linear-gradient(135deg, #1d4ed8, #2563eb);
  color: #fff;
  padding: 24px;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
}
.rc-badge {
  display: inline-block;
  font-size: 11px;
  background: rgba(255, 255, 255, 0.2);
  padding: 2px 8px;
  border-radius: 999px;
  margin-bottom: 8px;
}
.rc-hero h1 {
  margin: 0;
  font-size: 22px;
}
.rc-hero-meta {
  margin: 6px 0 0;
  font-size: 13px;
  opacity: 0.88;
}
.rc-kpis {
  display: grid;
  grid-template-columns: repeat(3, 1fr);
  gap: 12px;
  padding: 18px 24px;
  border-bottom: 1px solid #e2e8f0;
}
.rc-kpi {
  background: #f8fafc;
  border-radius: 10px;
  padding: 12px;
  text-align: center;
}
.rc-kpi strong {
  display: block;
  font-size: 20px;
  color: #1d4ed8;
}
.rc-kpi span {
  font-size: 12px;
  color: #64748b;
}
.rc-att-strip {
  display: grid;
  grid-template-columns: repeat(5, minmax(0, 1fr));
  gap: 8px;
  padding: 12px 24px;
  border-bottom: 1px solid #e2e8f0;
  background: #f8fafc;
}
.rc-att-chip {
  text-align: center;
  background: #ffffff;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  padding: 6px 4px;
}
.rc-att-chip span {
  display: block;
  font-size: 11px;
  color: #64748b;
}
.rc-att-chip strong {
  font-size: 14px;
  color: #0f172a;
}
.rc-section {
  padding: 18px 24px;
}
.rc-section h3,
.rc-note h3 {
  margin: 0 0 10px;
  font-size: 14px;
  color: #0f172a;
}
.rc-exam-list {
  display: flex;
  flex-direction: column;
  gap: 8px;
}
.rc-exam-row {
  display: flex;
  justify-content: space-between;
  align-items: center;
  padding: 8px 12px;
  background: #f8fafc;
  border-radius: 8px;
  font-size: 14px;
}
.rc-score {
  color: #1d4ed8;
}
.rc-note {
  margin: 0 24px 18px;
  padding: 14px 16px;
  background: #eff6ff;
  border-radius: 10px;
  border: 1px solid #bfdbfe;
}
.rc-note p {
  margin: 0;
  font-size: 14px;
  line-height: 1.6;
  color: #1e293b;
  white-space: pre-wrap;
}
.rc-sub {
  font-size: 13px;
  color: #64748b;
}
.rc-foot {
  padding: 12px 24px 18px;
  font-size: 12px;
  color: #94a3b8;
  text-align: right;
}
@media print {
  .no-print {
    display: none !important;
  }
  .rc-page {
    background: #fff;
    padding: 0;
  }
  .rc-shell {
    box-shadow: none;
  }
}
</style>
