<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../app/api'
import { ACTIONS, type CareLog } from '../app/incidents'
import { formatStamp } from '../app/format'
import { LEVEL_LABELS, METRICS, TREND_LABELS, type Insights, type MetricKey } from '../app/insights'
import AdviceList from './AdviceList.vue'
import TrendChart from './TrendChart.vue'

const props = defineProps<{ tankId: number; deviceId: string }>()
const insights = ref<Insights | null>(null), rows = ref<Record<string, any>[]>([]), limits = ref<Record<string, any>>({})
const logs = ref<CareLog[]>([]), error = ref(''), chosen = ref<MetricKey | null>(null)
const controller = new AbortController()
const metric = computed<MetricKey>(() => chosen.value ?? METRICS.find(m => insights.value?.metrics[m.key].forecast)?.key
  ?? METRICS.find(m => insights.value && !insights.value.metrics[m.key].reliable)?.key ?? 'temperature')
const range = computed<[number | null, number | null]>(() => metric.value === 'temperature' ? [limits.value.temperature_min_c ?? null, limits.value.temperature_max_c ?? null]
  : metric.value === 'ph' ? [limits.value.ph_min ?? null, limits.value.ph_max ?? null] : [limits.value.cloudy_below_pct ?? null, null])
const marks = computed(() => [
  ...(insights.value?.events ?? []).map(event => ({ time: event.at, label: 'Thay đổi đột ngột' })),
  ...logs.value.map(log => ({ time: log.performed_at, label: ACTIONS[log.action] })),
])
let busy = false
async function load() {
  if (busy || document.hidden) return
  busy = true
  try {
    const { signal } = controller, device = encodeURIComponent(props.deviceId)
    const result = await api<Insights>(`/tanks/${props.tankId}/insights`, { signal })
    const end = result.at ? Date.parse(result.at) : Date.now()
    const query = new URLSearchParams({ from: new Date(end - 6 * 3600000).toISOString(), to: new Date(end + 1000).toISOString() })
    const [history, settings, care] = await Promise.all([
      api<Record<string, any>[]>(`/devices/${device}/telemetry/range?${query}`, { signal }),
      api<{ values: Record<string, any> }>(`/devices/${device}/settings`, { signal }),
      api<CareLog[]>(`/tanks/${props.tankId}/care-logs?limit=20`, { signal }),
    ])
    insights.value = result; rows.value = history; limits.value = settings.values; logs.value = care; error.value = ''
  } catch (cause) { if (!controller.signal.aborted) error.value = (cause as Error).message }
  finally { busy = false }
}
const timer = setInterval(load, 60000)
onMounted(() => { void load(); document.addEventListener('visibilitychange', load) })
onBeforeUnmount(() => { controller.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', load) })
defineExpose({ load })
</script>
<template>
  <section class="insight" aria-labelledby="insight-title">
    <p v-if="error && !insights" role="alert" class="shell-error">{{ error }} <button type="button" class="shell-text-button" @click="load">Thử lại</button></p>
    <p v-else-if="!insights" role="status" class="shell-muted">Đang phân tích số đo…</p>
    <template v-else>
      <header><div><h2 id="insight-title">{{ insights.headline }}</h2><p>Phân tích số đo 6 giờ gần nhất, dự báo 2 giờ tới.</p></div>
        <span class="shell-chip" :class="insights.level === 'ok' ? 'is-normal' : insights.level === 'unknown' ? '' : 'is-warning'">{{ LEVEL_LABELS[insights.level] }}</span></header>
      <div class="metrics" role="group" aria-label="Chọn chỉ số để xem biểu đồ">
        <button v-for="item in METRICS" :key="item.key" type="button" :aria-pressed="metric === item.key" @click="chosen = item.key">
          <span class="name"><i :style="{ background: item.color }"></i>{{ item.name }}<em v-if="!insights.metrics[item.key].reliable">Kiểm tra đầu dò</em></span>
          <span class="direction">{{ TREND_LABELS[insights.metrics[item.key].trend] }}</span>
          <span v-if="insights.metrics[item.key].trend !== 'stable' || !insights.metrics[item.key].reliable" class="summary">{{ insights.metrics[item.key].summary }}</span>
        </button>
      </div>
      <TrendChart :metric="metric" :insights="insights" :rows="rows" :low="range[0]" :high="range[1]" :marks="marks"/>
      <div v-if="insights.advice.length || insights.events.length" class="details">
        <section v-if="insights.advice.length"><h3>Có thể do đâu</h3><AdviceList :items="insights.advice"/></section>
        <section v-if="insights.events.length"><h3>Thay đổi đột ngột gần đây</h3><ul><li v-for="event in insights.events" :key="event.at"><small>{{ formatStamp(event.at) }}</small>{{ event.text }}</li></ul></section>
      </div>
      <p v-if="insights.advice.length" class="note">Gợi ý dựa trên diễn biến số đo và nhật ký chăm sóc, không thay cho kiểm tra trực tiếp.</p>
    </template>
  </section>
</template>
<style scoped>
.insight { background:var(--surface); border:1px solid var(--border); border-radius:var(--radius-lg); padding:20px; margin:12px 20px 4px; display:grid; gap:18px; min-width:0; overflow-wrap:anywhere }
.insight header { display:flex; justify-content:space-between; align-items:flex-start; gap:16px }
.insight h2 { margin:0; font-size:20px; line-height:1.35 }
.insight h3 { margin:0 0 12px; font-size:15px }
.insight header p,.note { margin:4px 0 0; color:var(--text-secondary); font-size:13px }
.insight .shell-chip { flex:none }
.metrics { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:12px }
.metrics button { display:grid; gap:5px; align-content:start; text-align:left; padding:14px; font:inherit; color:var(--text); background:transparent; border:1px solid var(--border); border-radius:var(--radius-md); cursor:pointer }
.metrics button:hover { background:var(--surface-hover) }
.metrics button[aria-pressed=true] { border-color:var(--accent); background:var(--accent-soft) }
.name { display:flex; flex-wrap:wrap; align-items:center; gap:8px; font-size:13px; color:var(--text-secondary) }
.name i { width:10px; height:10px; border-radius:50% }
.name em { font-style:normal; color:var(--warning-text) }
.direction { font-size:16px; font-weight:600 }
.summary { font-size:13px; line-height:1.5; color:var(--text-secondary) }
.details { display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,300px),1fr)); gap:24px; border-top:1px solid var(--border); padding-top:18px }
.details ul { list-style:none; margin:0; padding:0; display:grid; gap:12px; font-size:14px; line-height:1.55 }
.details small { display:block; color:var(--text-muted) }
.note { margin:0 }
@media(min-width:1024px) { .insight { flex:none } }
@media(max-width:700px) { .insight { margin:12px 16px 4px; padding:16px 14px } .metrics { grid-template-columns:1fr; gap:8px } .metrics button { grid-template-columns:1fr auto; padding:12px } .metrics .summary { grid-column:1/-1 } .direction { font-size:14px } }
</style>
