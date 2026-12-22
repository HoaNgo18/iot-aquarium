<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../app/api'
import { ACTIONS, incidentHref, type CareLog } from '../app/incidents'
import { needsAttention, type Insights } from '../app/insights'
import AppIcon from './AppIcon.vue'
import TrendChart from './TrendChart.vue'

// Shown only when there is something to do. Current values and connection state are already on the cards below.
const props = defineProps<{ tankId: number; deviceId: string }>()
const emit = defineEmits<{ loaded: [insights: Insights | null] }>()
const insights = ref<Insights | null>(null), rows = ref<Record<string, any>[]>([]), limits = ref<Record<string, any>>({}), logs = ref<CareLog[]>([])
const controller = new AbortController()
const metric = computed(() => insights.value?.focus && insights.value.metrics[insights.value.focus].forecast ? insights.value.focus : null)
const advice = computed(() => insights.value?.advice[0])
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
    if (result.at && result.focus && result.metrics[result.focus].forecast) {
      const end = Date.parse(result.at)
      const query = new URLSearchParams({ from: new Date(end - 6 * 3600000).toISOString(), to: new Date(end + 1000).toISOString() })
      const [history, settings, care] = await Promise.all([
        api<Record<string, any>[]>(`/devices/${device}/telemetry/range?${query}`, { signal }),
        api<{ values: Record<string, any> }>(`/devices/${device}/settings`, { signal }),
        api<CareLog[]>(`/tanks/${props.tankId}/care-logs?limit=20`, { signal }),
      ])
      rows.value = history; limits.value = settings.values; logs.value = care
    }
    insights.value = result
    emit('loaded', result)
  } catch { if (!controller.signal.aborted) { insights.value = null; emit('loaded', null) } } // An old verdict is worse than none.
  finally { busy = false }
}
const timer = setInterval(load, 30000)
onMounted(() => { void load(); document.addEventListener('visibilitychange', load) })
onBeforeUnmount(() => { controller.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', load) })
</script>
<template>
  <section v-if="needsAttention(insights)" class="insight" :class="`is-${insights.level}`" aria-labelledby="insight-title">
    <header>
      <h2 id="insight-title">{{ insights.headline }}</h2>
      <a v-if="insights.alert_id" :href="incidentHref(deviceId, insights.alert_id)">Xem sự cố <AppIcon name="arrow" :size="16"/></a>
    </header>
    <template v-if="advice">
      <p><b>Nên làm:</b> {{ advice.check }}</p>
      <p class="reason">Có thể do: {{ advice.cause }}. {{ advice.evidence }}</p>
    </template>
    <TrendChart v-if="metric" :metric="metric" :insights="insights" :rows="rows" :low="range[0]" :high="range[1]" :marks="marks"/>
  </section>
</template>
<style scoped>
.insight { margin:12px 20px 0; padding:12px 16px; background:var(--surface); border:1px solid var(--border); border-left:3px solid var(--warning); border-radius:var(--radius-md); min-width:0; overflow-wrap:anywhere }
.insight.is-act { border-left-color:var(--danger) }
.insight header { display:flex; align-items:baseline; justify-content:space-between; gap:4px 16px; flex-wrap:wrap }
.insight h2 { margin:0; font-size:16px; line-height:1.4 }
.insight a { display:inline-flex; align-items:center; gap:6px; font-size:13px; text-decoration:none }
.insight a:hover { text-decoration:underline }
.insight p { margin:4px 0 0; font-size:14px; line-height:1.5; max-width:90ch }
.insight .reason { color:var(--text-secondary); font-size:13px }
.insight .trend { margin-top:12px }
@media(min-width:1024px) { .insight { flex:none } }
@media(max-width:700px) { .insight { margin:12px 16px 0 } }
</style>
