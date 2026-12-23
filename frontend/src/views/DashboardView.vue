<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import template from '../dashboard/template.html?raw'
import { mountDashboard } from '../dashboard/dashboard.js'
import { useSession } from '../app/session'
import { api } from '../app/api'
import { openRemark, type Advice, type Insights } from '../app/insights'
import { setUnsaved } from '../app/leave'
import { useRealtime } from '../composables/useRealtime'

const props = defineProps<{ deviceId: string; tankId: number }>()
const session = useSession()
const root = ref<HTMLElement | null>(null)
const deviceId = ref(props.deviceId)
let dashboard: ReturnType<typeof mountDashboard> | undefined
const { state: realtime } = useRealtime(deviceId, async () => { await dashboard?.refresh() })
const lifetime = new AbortController()
let remarkTimer: ReturnType<typeof setInterval> | undefined
async function loadRemark() {
  const item = await api<Insights>(`/tanks/${props.tankId}/insights`, { signal: lifetime.signal }).catch(() => null)
  if (!lifetime.signal.aborted) dashboard?.setRemark(openRemark(item))
}
const label = () => realtime.value === 'connected' ? 'Live' : 'Đang kết nối lại'
onMounted(() => {
  dashboard = mountDashboard(root.value!, props.deviceId, label, async (id, signal) => {
    const items = await api<Advice[]>(`/tanks/${props.tankId}/alerts/${id}/advice`, { signal })
    return items[0]?.check
  }, () => void session.refresh(true))
  setUnsaved(() => dashboard?.dirty() ?? false)
  void loadRemark()
  remarkTimer = setInterval(loadRemark, 30000)
})
onBeforeUnmount(() => { lifetime.abort(); clearInterval(remarkTimer); setUnsaved(null); dashboard?.dispose() })
</script>

<template>
  <!-- Trusted bundled markup. All server text is escaped by the dashboard renderer. -->
  <div ref="root" class="monitoring-dashboard" v-html="template"></div>
</template>
