<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as echarts from 'echarts/core'
import { BarChart } from 'echarts/charts'
import { GridComponent, TooltipComponent, TitleComponent } from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'
import { useThemeStore } from '@/stores/theme'

echarts.use([BarChart, GridComponent, TooltipComponent, TitleComponent, CanvasRenderer])

const props = defineProps<{
  title: string
  labels: string[]
  values: number[]
}>()

const themeStore = useThemeStore()
const chartEl = ref<HTMLDivElement | null>(null)
let instance: echarts.ECharts | null = null

function resolveIsDark(): boolean {
  if (themeStore.mode === 'dark') return true
  if (themeStore.mode === 'system' && typeof window !== 'undefined') {
    return window.matchMedia?.('(prefers-color-scheme: dark)').matches ?? false
  }
  return false
}

function renderChart() {
  if (!chartEl.value) return
  if (!instance) {
    instance = echarts.init(chartEl.value)
  }
  const isDark = resolveIsDark()
  const titleColor = isDark ? '#F1F5F9' : '#0F172A'
  const axisColor = isDark ? '#94A3B8' : '#475569'
  const splitLineColor = isDark ? 'rgba(148, 163, 184, 0.16)' : '#E2E8F0'
  instance.setOption({
    title: { text: props.title, left: 0, textStyle: { fontSize: 14, color: titleColor } },
    tooltip: { trigger: 'axis' },
    grid: { left: 36, right: 16, top: 40, bottom: 28 },
    xAxis: {
      type: 'category',
      data: props.labels,
      axisLabel: { color: axisColor },
      axisLine: { lineStyle: { color: splitLineColor } }
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      axisLabel: { color: axisColor },
      splitLine: { lineStyle: { color: splitLineColor } }
    },
    series: [
      {
        type: 'bar',
        data: props.values,
        itemStyle: { color: isDark ? '#4E83FF' : '#165DFF', borderRadius: [6, 6, 0, 0] }
      }
    ]
  })
}

let resizeObserver: ResizeObserver | null = null
let darkMql: MediaQueryList | null = null

watch(() => [props.title, props.labels, props.values, themeStore.mode], renderChart, { deep: true })
onMounted(() => {
  renderChart()
  if (typeof window !== 'undefined' && typeof window.matchMedia === 'function') {
    darkMql = window.matchMedia('(prefers-color-scheme: dark)')
    darkMql.addEventListener?.('change', renderChart)
  }
  if (typeof ResizeObserver !== 'undefined' && chartEl.value) {
    resizeObserver = new ResizeObserver(() => {
      instance?.resize()
    })
    resizeObserver.observe(chartEl.value)
  }
})
onBeforeUnmount(() => {
  darkMql?.removeEventListener?.('change', renderChart)
  darkMql = null
  resizeObserver?.disconnect()
  resizeObserver = null
  instance?.dispose()
  instance = null
})
</script>

<template>
  <div ref="chartEl" class="chart-box" :aria-label="title" />
</template>

<style scoped>
.chart-box {
  width: 100%;
  height: 240px;
}
</style>
