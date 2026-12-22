<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { api } from '../app/api'
import { ACTIONS, type CareLog } from '../app/incidents'
import type { Insights } from '../app/insights'
import TrendChart from './TrendChart.vue'

// Where the reading is heading, shown on the open incident that the forecast belongs to.
const props = defineProps<{ tankId: number; deviceId: string; alertId: number }>()
const insights = ref<Insights | null>(null), rows = ref<Record<string, any>[]>([]), limits = ref<Record<string, any>>({}), logs = ref<CareLog[]>([])
const controller = new AbortController()
const metric = computed(() => insights.value?.alert_id === props.alertId && insights.value.focus && insights.value.metrics[insights.value.focus].forecast ? insights.value.focus : null)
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
  } catch { if (!controller.signal.aborted) insights.value = null } // An old verdict is worse than none.
  finally { busy = false }
}
const timer = setInterval(load, 30000)
onMounted(() => { void load(); document.addEventListener('visibilitychange', load) })
onBeforeUnmount(() => { controller.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', load) })
</script>
<template>
  <section v-if="insights && metric" class="incident-chart"><h2>Dự báo 2 giờ tới</h2>
    <TrendChart :metric="metric" :insights="insights" :rows="rows" :low="range[0]" :high="range[1]" :marks="marks"/>
  </section>
</template>
