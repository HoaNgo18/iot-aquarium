<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { api } from '../app/api'
import { usualNotes, type Insights } from '../app/insights'
import { useSession } from '../app/session'
import CareLogPanel from '../components/CareLogPanel.vue'
import DashboardView from './DashboardView.vue'
const props = defineProps<{ deviceId: string }>()
const session = useSession(), state = session.state
const tank = computed(() => state.tanks.find(item => item.device_id === props.deviceId))
const insights = ref<Insights | null>(null), usual = computed(() => usualNotes(insights.value, !tank.value?.open_alerts))
// One line per card: what is usual at this hour, or a problem that has no alert yet. Alerts are told once, by the alerts.
const controller = new AbortController()
async function load() {
  const id = tank.value?.id
  if (!id || document.hidden) return
  let result: Insights | null = null
  try { result = await api<Insights>(`/tanks/${id}/insights`, { signal: controller.signal }) } catch { /* The page works without them. */ }
  if (id === tank.value?.id) insights.value = result
}
watch(() => tank.value?.id, () => { insights.value = null; void load() }, { immediate: true })
const timer = setInterval(load, 30000)
document.addEventListener('visibilitychange', load)
onBeforeUnmount(() => { controller.abort(); clearInterval(timer); document.removeEventListener('visibilitychange', load) })
</script>
<template>
  <section class="shell-detail">
    <div v-if="state.tanksError && !state.loadedTanks" class="shell-error-box" role="alert"><p>{{ state.tanksError }}</p><button type="button" class="shell-button" @click="session.refresh(true)">Thử lại</button></div>
    <p v-else-if="!state.loadedTanks" class="shell-loading" role="status">Đang tìm bể…</p>
    <div v-else-if="!tank" class="shell-empty"><h2>Không tìm thấy bể</h2><p>Bể này chưa được ghép nối với tài khoản của bạn.</p><a href="#/tanks" class="shell-button">Về Bể của tôi</a></div>
    <template v-else><DashboardView :key="deviceId" :device-id="deviceId" :usual="usual"/><details class="tank-care-section"><summary>Nhật ký chăm sóc · ghi lại việc đã làm</summary><CareLogPanel :key="tank.id" :tank-id="tank.id" :device-id="deviceId"/></details></template>
  </section>
</template>
